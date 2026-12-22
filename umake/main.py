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
    umake first.pdf second.pdf

    '''
    import argparse
    parser = argparse.ArgumentParser(description='Convert files')
    parser.add_argument('targets', metavar='target', type=pathlib.Path, help='Target file(s) to generate', nargs='*')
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
    if not args.targets and args.supports is None and not args.list:
        parser.error('a target file is required (unless --supports or --list is used)')
    return args


def make_target(target, args):
    '''Generate a single target, returning the exit status'''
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
    converter = cs.registry[(ext1, c.suffix.lower())]
    if args.dry_run:
        for command in converter.commands(target, c):
            print(shlex.join(command))
        return 0
    existing = [p for p in [target, *converter.extra_outputs(target.resolve())] if p.exists()]
    if existing:
        for p in existing:
            is_newer = p.stat().st_mtime > c.stat().st_mtime
            print(f'{"Directory" if p.is_dir() else "File"} {p} already exists ({"and is newer" if is_newer else "but is older"})', end=' ')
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
    try:
        converter(target, c)
    except FileNotFoundError as e:
        sys.stderr.write(f'{e.filename}: not found — is it installed?\n')
        return 1
    except subprocess.CalledProcessError as e:
        sys.stderr.write(f'Conversion failed: `{" ".join(map(str, e.cmd))}` exited with status {e.returncode}\n')
        return 1
    except (cs.ConversionError, OSError) as e:
        sys.stderr.write(f'Conversion failed: {e}\n')
        return 1
    return 0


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
    # Attempt every target, even if an earlier one fails
    status = 0
    for target in args.targets:
        if make_target(target, args) != 0:
            status = 1
    return status

if __name__ == '__main__':
    sys.exit(main())
