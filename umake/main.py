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
    parser.add_argument('--sheet',
                        help='Sheet to export when converting a spreadsheet to CSV (name or number, starting at 1)')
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


def ask_number(prompt, first, last):
    '''Ask for a number between `first` and `last` (None if there is no input)'''
    while True:
        try:
            i = int(input(prompt))
        except EOFError:
            return None
        except ValueError:
            print('Please enter a number')
            continue
        if first <= i <= last:
            return i
        print(f'Please enter a number between {first} and {last}')


def select_sheet(src, requested):
    '''Return the converter for the sheet to export, or None if none was selected'''
    sheets = cs.list_sheets(src)
    if requested is not None:
        if sheets is not None and requested in sheets:
            return cs.SpreadsheetToCsvConverter(sheet=sheets.index(requested) + 1)
        if requested.isdecimal() and int(requested) >= 1 and (sheets is None or int(requested) <= len(sheets)):
            return cs.SpreadsheetToCsvConverter(sheet=int(requested))
        if sheets is None:
            sys.stderr.write(f'Cannot read the sheet names in {src}, use a sheet number (starting at 1)\n')
        else:
            sys.stderr.write(f'No sheet {requested} in {src} (available: {", ".join(sheets)})\n')
        return None
    if sheets is None:
        sys.stderr.write(f'Warning: cannot check whether {src} has several sheets, exporting only the first '
                         '(use --sheet to choose another by number)\n')
        return cs.SpreadsheetToCsvConverter()
    if len(sheets) == 1:
        return cs.SpreadsheetToCsvConverter()
    print(f'{src} has several sheets, but a CSV file can only contain one:')
    for i, name in enumerate(sheets, start=1):
        print(f'[{i}] {name}')
    i = ask_number('Which one do you want to export? ', 1, len(sheets))
    if i is None:
        sys.stderr.write('\nNo sheet selected (use --sheet to choose one by name or number)\n')
        return None
    return cs.SpreadsheetToCsvConverter(sheet=i)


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
        i = ask_number('Which one do you want to convert? ', 0, len(candidates) - 1)
        if i is None:
            sys.stderr.write('\nNo source file selected (use --from to choose one by extension)\n')
            return 1
        c = candidates[i]
    else:
        [c] = candidates
    converter = cs.registry[(ext1, c.suffix.lower())]
    if isinstance(converter, cs.SpreadsheetToCsvConverter):
        converter = select_sheet(c, args.sheet)
        if converter is None:
            return 1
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
