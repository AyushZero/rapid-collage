from __future__ import annotations
import math
import os
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from .media import binary, probe, render_photo, CREATE_FLAGS
from .geometry import ffmpeg_filter

class Cancelled(Exception):
    pass

class Exporter:
    def __init__(self, project, cancel, progress=lambda *args: None):
        self.project, self.cancel, self.progress = project, cancel, progress
        self.started = time.monotonic()

    def check(self):
        if self.cancel.is_set():
            raise Cancelled()

    def command(self, args, cwd=None):
        self.check()
        with tempfile.TemporaryFile() as log:
            process = subprocess.Popen([binary('ffmpeg'), '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', *args],
                                       stdout=subprocess.DEVNULL, stderr=log, creationflags=CREATE_FLAGS, cwd=cwd)
            while process.poll() is None:
                if self.cancel.wait(.1):
                    process.kill()
                    process.wait()
                    raise Cancelled()
            if process.returncode:
                log.seek(0)
                raise RuntimeError(log.read().decode(errors='replace')[-3000:])

    def notify(self, index, total, name):
        elapsed = time.monotonic() - self.started
        eta = elapsed / index * (total-index) if index else 0
        self.progress(index, total, name, eta)

    def video(self, item, output, montage=False):
        p = self.project
        w, h, duration, audio = probe(item.path)
        item.width, item.height, item.duration = w, h, duration
        length = item.length(p.photo_duration)
        if length <= 0:
            raise ValueError('Empty trim range')
        args = ['-ss', str(item.trim_start), '-i', item.path]
        if montage and (item.mute or not audio):
            args += ['-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo']
        args += ['-t', str(length), '-map', '0:v:0', '-vf', ffmpeg_filter(item, p.width, p.height)]
        if montage:
            args += ['-map', '1:a:0' if item.mute or not audio else '0:a:0', '-af',
                     f'aresample=48000:async=1:first_pts=0,apad,volume={p.video_volume}', '-r', str(p.fps)]
        elif item.mute or not audio:
            args += ['-an']
        else:
            args += ['-map', '0:a:0', '-af', 'aresample=async=1:first_pts=0']
        args += ['-c:v', 'libx264', '-preset', 'fast', '-crf', '18', '-pix_fmt', 'yuv420p',
                 '-c:a', 'aac', '-ar', '48000', '-ac', '2', '-video_track_timescale', '90000',
                 '-movflags', '+faststart', str(output)]
        self.command(args)

    @staticmethod
    def unique(path):
        candidate, i = path, 1
        while candidate.exists():
            candidate = path.with_name(f'{path.stem}_{i}{path.suffix}')
            i += 1
        return candidate

    def batch(self, folder, photo_format='JPEG'):
        folder = Path(folder).resolve()
        folder.mkdir(parents=True, exist_ok=True)
        items = [i for i in self.project.items if not i.excluded]
        failures = []
        for index, item in enumerate(items, 1):
            self.check()
            suffix = ('.jpg' if photo_format == 'JPEG' else '.png') if item.is_photo else '.mp4'
            target = self.unique(folder / f'{index:04d}_{Path(item.path).stem}{suffix}')
            temp = target.with_name('.rapid-' + uuid.uuid4().hex + suffix)
            try:
                if item.is_photo:
                    render_photo(item, self.project.width, self.project.height).save(temp, format=photo_format, quality=95)
                else:
                    self.video(item, temp)
                self.check()
                os.replace(temp, target)
            except Cancelled:
                raise
            except Exception as exc:
                failures.append(f'{item.path}: {exc}')
            finally:
                temp.unlink(missing_ok=True)
            self.notify(index, len(items), Path(item.path).name)
        return failures

    def montage(self, target):
        p = self.project
        items = [i for i in p.items if not i.excluded]
        if not items:
            raise ValueError('No included media')
        target = Path(target).resolve()
        if target.resolve() in {Path(i.path).resolve() for i in p.items}:
            raise ValueError('Output cannot overwrite a source')
        if target.exists():
            raise ValueError('Output already exists. Choose a new filename.')
        # Each segment is encoded once; final assembly copies video unless fades are requested.
        with tempfile.TemporaryDirectory(prefix='rapid-batch-', dir=target.parent) as working:
            root = Path(working)
            segments = []
            duration = 0
            for n, item in enumerate(items):
                self.check()
                dest = root / f'{n:06d}.mp4'
                if item.is_photo:
                    still = root / 'still.png'
                    render_photo(item, p.width, p.height).save(still)
                    frames = max(1, round(item.length(p.photo_duration)*p.fps))
                    length = frames / p.fps
                    self.command(['-loop', '1', '-framerate', str(p.fps), '-i', str(still),
                                  '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-t', str(length),
                                  '-c:v', 'libx264', '-preset', 'fast', '-crf', '18', '-pix_fmt', 'yuv420p',
                                  '-c:a', 'aac', '-ar', '48000', '-ac', '2', '-video_track_timescale', '90000', str(dest)])
                else:
                    self.video(item, dest, montage=True)
                duration += probe(str(dest))[2]
                segments.append(dest)
                self.notify(n+1, len(items)+1, Path(item.path).name)
            listing = root / 'segments.txt'
            listing.write_text(''.join(f"file '{s.name}'\n" for s in segments), encoding='utf-8')
            joined = root / 'joined.mp4'
            # A relative list opened from its own directory also handles '#' in Windows paths.
            self.command(['-f', 'concat', '-safe', '0', '-i', listing.name, '-c', 'copy', str(joined)], cwd=root)
            args = ['-i', str(joined)]
            filters = []
            if p.music:
                args += ['-stream_loop', '-1', '-i', p.music]
                filters += [f'[1:a]volume={p.music_volume}[music]', '[0:a][music]amix=inputs=2:duration=first:normalize=0[a]']
                audio = '[a]'
            else:
                audio = '[0:a]'
            fade = min(p.audio_fade, duration/2)
            if fade:
                filters += [f'{audio}afade=t=in:d={fade},afade=t=out:st={duration-fade}:d={fade}[finalaudio]']
                audio = '[finalaudio]'
            if filters:
                args += ['-filter_complex', ';'.join(filters), '-map', '0:v', '-map', audio]
            else:
                args += ['-map', '0:v', '-map', '0:a']
            fade = min(p.video_fade, duration/2)
            if fade:
                args += ['-vf', f'fade=t=in:d={fade},fade=t=out:st={duration-fade}:d={fade}',
                         '-c:v', 'libx264', '-crf', '18', '-preset', 'fast']
            else:
                args += ['-c:v', 'copy']
            finished = root / 'finished.mp4'
            args += ['-c:a', 'aac' if filters else 'copy', '-t', str(duration), '-movflags', '+faststart', str(finished)]
            self.command(args)
            self.check()
            os.replace(finished, target)
            self.notify(len(items)+1, len(items)+1, target.name)
        return []
