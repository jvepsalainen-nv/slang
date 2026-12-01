"""Create independent fixtures for a trial run from the exact committed tree."""
import argparse
from pathlib import Path
import subprocess
import tempfile
import zipfile

def stage(repo, dest):
    if dest.exists():
        raise ValueError(f"stage must be a new directory: {dest}")
    dest.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / 'source.zip'
        subprocess.run(['git', '-c', 'safe.directory='+str(repo.resolve()), 'archive', '--format=zip', '-o', str(archive), 'HEAD', '--',
                        '.', ':(exclude)external'], cwd=repo, check=True)
        with zipfile.ZipFile(archive) as source:
            source.extractall(dest)
    import os
    if os.name == 'nt':
        # PowerShell can create a junction without symlink privileges.
        env = dict(os.environ, SLANG_TRIAL_EXT=str(repo/'external'), SLANG_TRIAL_LINK=str(dest/'external'))
        subprocess.run(['powershell','-NoProfile','-Command',
                       'New-Item -ItemType Junction -Path $env:SLANG_TRIAL_LINK -Target $env:SLANG_TRIAL_EXT | Out-Null'],
                       env=env, check=True)
    else:
        (dest/'external').symlink_to(repo/'external',target_is_directory=True)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('repo',type=Path);p.add_argument('dest',type=Path)
    args=p.parse_args();stage(args.repo.resolve(),args.dest.resolve())
