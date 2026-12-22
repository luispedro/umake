import sys
import pathlib
import shlex
import subprocess
from umake import converters as cs


def parse_args(args):
    '''Parse command line arguments
    Valid examples:

    umake file.pdf
    umake --force file.pdf

    '''
    import argparse
    parser = argparse.ArgumentParser(description='Convert files')
    parser.add_argument('target', type=pathlib.Path, help='Target file to generate', nargs='?')
    parser.add_argument('--force', action='store_true', help='Execute even if target file exists')
    parser.add_argument('--dry-run', action='store_true', help='Print the commands without running them')
    parser.add_argument('--from',
                        dest='source_ext',
                        metavar='EXT',
                        help='Only consider source files with this extension')
    parser.add_argument('--supports',
                        action='store',
                        nargs=2,
                        help='Check if conversion is supported',
                        metavar=('ext1', 'ext2'))
    parser.add_argument('--list', action='store_true', help='List all supported conversions')
    args = parser.parse_args(args)
    if args.target is None and args.supports is None and not args.list:
        parser.error('a target file is required (unless --supports or --list is used)')
    return args


def _file_state(path):
    '''Return a value that changes when `path` is rewritten (None if missing)'''
    try:
        st = path.stat()
    except FileNotFoundError:
        return None
    return (st.st_mtime_ns, st.st_size, st.st_ino)


def main(args=None):
    args = parse_args(sys.argv[1:] if args is None else args)
    if args.list:
        print('Supported conversions:')
        for target, src in sorted(cs.registry, key=lambda k: (k[1], k[0])):
            print(f'  {src[1:]} -> {target[1:]}')
        return 0
    if args.supports:
        ext1, ext2 = [e.lower().removeprefix('.') for e in args.supports]
        if (f'.{ext2}', f'.{ext1}') in cs.registry:
            print(f'Conversion from {ext1} to {ext2} is supported')
            return 0
        else:
            print(f'Conversion from {ext1} to {ext2} is not supported')
            return 1
    target = args.target
    if not target.suffix:
        sys.stderr.write(f'Target {target} has no suffix, cannot determine what to convert to\n')
        return 1
    ext1 = target.suffix.lower()
    if not target.absolute().parent.is_dir():
        sys.stderr.write(f'Directory {target.parent} does not exist\n')
        return 1
    candidates = []
    for c in sorted(target.absolute().parent.iterdir()):
        if c.stem == target.stem and c.suffix.lower() != ext1:
            if (ext1, c.suffix.lower()) in cs.registry and c.is_file():
                candidates.append(c)
    if args.source_ext is not None:
        source_suffix = '.' + args.source_ext.lower().removeprefix('.')
        candidates = [c for c in candidates if c.suffix.lower() == source_suffix]
    if len(candidates) == 0:
        sys.stderr.write(f'No candidates found for {target}\n')
        return 1
    elif len(candidates) > 1:
        print(f'Multiple candidates found for {target}:')
        for i,c in enumerate(candidates):
            print(f'[{i}] {c}')
        while True:
            try:
                i = input('Which one do you want to convert? ')
                i = int(i)
            except EOFError:
                sys.stderr.write('\nNo source file selected (use --from to choose one by extension)\n')
                return 1
            except ValueError:
                print('Please enter a number')
                continue
            if 0 <= i < len(candidates):
                break
            print(f'Please enter a number between 0 and {len(candidates)-1}')
        c = candidates[i]
    else:
        [c] = candidates
    if args.dry_run:
        for command in cs.registry[(ext1, c.suffix.lower())].commands(target, c):
            print(shlex.join(command))
        return 0
    if target.exists():
        is_newer = target.stat().st_mtime > c.stat().st_mtime
        print(f'File {target} already exists ({"and is newer" if is_newer else "but is older"})', end=' ')
        if not args.force:
            try:
                answer = input('Do you want to overwrite it? [y/N] ')
            except EOFError:
                sys.stderr.write('\nNo answer given, not overwriting (use --force to overwrite)\n')
                return 1
            if answer not in ['y', 'Y']:
                return 0
        else:
            print('Overwriting')
    before = _file_state(target)
    try:
        cs.registry[(ext1, c.suffix.lower())](target, c)
    except FileNotFoundError as e:
        sys.stderr.write(f'{e.filename}: not found — is it installed?\n')
        return 1
    except subprocess.CalledProcessError as e:
        sys.stderr.write(f'Conversion failed: `{" ".join(map(str, e.cmd))}` exited with status {e.returncode}\n')
        return 1
    # Some tools (e.g., libreoffice) can exit with status 0 even if they fail
    after = _file_state(target)
    if after is None:
        sys.stderr.write(f'Conversion failed: {target} was not created\n')
        return 1
    if after == before:
        sys.stderr.write(f'Conversion failed: {target} was not updated\n')
        return 1
    return 0

if __name__ == '__main__':
    sys.exit(main())
