import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import zipfile
from xml.etree import ElementTree

registry = {}

class ConversionError(Exception):
    pass

def register_converter(cls):
    cls.register(registry)
    return cls


class Converter:
    def extra_outputs(self, target):
        '''Paths that may be written in addition to `target`'''
        return []

class SubprocessConverter(Converter):
    # Set if the command writes files relative to the current directory
    run_in_output_directory = False

    def __init__(self, **kwargs):
        self.quiet = kwargs.get('quiet', False)

    @classmethod
    def register(cls, registry):
        for k in cls._conversions:
            registry[k] = cls()

    def build_command(self, target, src):
        raise NotImplementedError

    def commands(self, target, src):
        '''List of commands to run, in order'''
        return [self.build_command(str(target), str(src))]

    def prepare_output_directory(self, outdir, src):
        pass

    def find_output(self, expected):
        '''Path of the generated file, for tools that may not use the expected name'''
        return expected

    def __call__(self, target, src):
        '''Convert `src` to `target`

        The tools write to a temporary directory and `target` is only replaced
        if they succeed. The temporary directory is next to `target` so that
        the final move stays within one filesystem.'''
        src = pathlib.Path(src).absolute()
        suffix = pathlib.Path(target).suffix.lower()
        # Follow symlinks so that they are written through, not replaced
        target = pathlib.Path(target).resolve()
        with tempfile.TemporaryDirectory(prefix='.umake-', dir=target.parent) as outdir:
            outdir = pathlib.Path(outdir)
            self.prepare_output_directory(outdir, src)
            # libreoffice and xelatex name their output after the source stem,
            # and inkscape lowercases the suffix
            output = outdir / (src.stem + suffix)
            for command in self.commands(output, src):
                if not self.quiet:
                    print(' '.join(map(str,command)), flush=True)
                if self.run_in_output_directory:
                    subprocess.check_call(command, cwd=outdir)
                else:
                    subprocess.check_call(command)
            output = self.find_output(output)
            # Some tools (e.g., libreoffice) can exit with status 0 even if they fail
            if not output.is_file():
                raise ConversionError(f'{command[0]} did not produce any output')
            for extra in self.extra_outputs(output):
                if extra.is_dir():
                    # Merge, so that unrelated files already there are kept
                    shutil.copytree(extra, target.parent / extra.name, dirs_exist_ok=True)
            os.replace(output, target)

@register_converter
class InkscapeConverter(SubprocessConverter):
    _conversions = (
                ('.pdf', '.svg'),
                ('.png', '.svg'),
                )
    def build_command(self, target, src):
        return ['inkscape'
                , '--export-filename', target
                ,'--export-dpi=300'
                ,src]

@register_converter
class PandocConverter(SubprocessConverter):
    _conversions = (
        ('.docx', '.md'),
        ('.pdf', '.md'),
        ('.html', '.md'),
        ('.md', '.html'),
        ('.docx', '.html'),
    )

    def build_command(self, target, src):
        return [
            'pandoc',
            src,
            '-o',
            target,
        ]

@register_converter
class PandocDocxToMarkdownConverter(PandocConverter):
    _conversions = (
        ('.md', '.docx'),
    )
    # The media directory is given as a relative path, as pandoc copies it
    # verbatim into the image links
    run_in_output_directory = True

    def extra_outputs(self, target):
        target = pathlib.Path(target)
        # Many Markdown renderers do not accept links with spaces
        name = re.sub(r'[^\w.-]+', '_', target.stem) + '_media'
        return [target.with_name(name)]

    def build_command(self, target, src):
        [media] = self.extra_outputs(target)
        return super().build_command(target, src) + [f'--extract-media={media.name}']


@register_converter
class XelateXConverter(SubprocessConverter):
    _conversions = (
            ('.pdf', '.tex'),
            )

    def build_command(self, target, src):
        return ['xelatex',
                '-interaction=nonstopmode',
                '-halt-on-error',
                '-output-directory', str(pathlib.Path(target).absolute().parent),
                src]

    def commands(self, target, src):
        # Auxiliary files are not kept between invocations, so run three times
        # to get cross-references and tables of contents up to date
        return super().commands(target, src) * 3

    def prepare_output_directory(self, outdir, src):
        # \include{chapters/intro} writes chapters/intro.aux in the output
        # directory, but xelatex does not create the subdirectory
        text = src.read_text(encoding='utf-8', errors='replace')
        for included in re.findall(r'\\include\s*\{([^}]+)\}', text):
            subdir = (outdir / included.strip()).parent.resolve()
            if subdir.is_relative_to(outdir):
                subdir.mkdir(parents=True, exist_ok=True)


@register_converter
class LibreOfficeConverter(SubprocessConverter):
    _conversions = (('.pdf', '.docx'),
                    ('.pdf', '.doc'),
                    ('.pdf', '.odt'),
                    ('.pdf', '.rtf'),
                    ('.pdf', '.pptx'),
                    ('.pdf', '.ppt'),
                   )

    def output_filter(self):
        return 'pdf'

    def build_command(self, target, src):
        return ['libreoffice',
                '--headless',
                '--convert-to', self.output_filter(),
                '--outdir', str(pathlib.Path(target).absolute().parent),
                src]


def list_sheets(path):
    '''Names of the sheets in a spreadsheet, in order

    Returns None if they cannot be determined (e.g., for the binary .xls format)'''
    def local_name(name):
        return name.rsplit('}', 1)[-1]

    member, tag = {
        '.xlsx': ('xl/workbook.xml', 'sheet'),
        '.ods': ('content.xml', 'table'),
    }.get(pathlib.Path(path).suffix.lower(), (None, None))
    if member is None:
        return None
    try:
        with zipfile.ZipFile(path) as z:
            root = ElementTree.fromstring(z.read(member))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, RuntimeError, NotImplementedError):
        return None
    if tag == 'sheet':
        parents = [e for e in root if local_name(e.tag) == 'sheets']
    else:
        # only direct children, as tables can be nested in cells
        parents = [e for e in root.iter() if local_name(e.tag) == 'spreadsheet']
    names = [value
             for parent in parents
             for e in parent if local_name(e.tag) == tag
             for key, value in e.attrib.items() if local_name(key) == 'name']
    return names or None


@register_converter
class SpreadsheetToCsvConverter(LibreOfficeConverter):
    _conversions = (('.csv', '.xlsx'),
                    ('.csv', '.xls'),
                    ('.csv', '.ods'),
                   )

    def __init__(self, sheet=None, **kwargs):
        '''`sheet` is the number of the sheet to export, starting at 1 (default: first)'''
        super().__init__(**kwargs)
        self.sheet = sheet

    def output_filter(self):
        if self.sheet is None:
            return 'csv'
        # Comma-separated, double quotes, UTF-8 (76), from line 1, cells as
        # displayed. The last field is the sheet number. See
        # https://help.libreoffice.org/latest/en-US/text/shared/guide/csv_params.html
        return f'csv:Text - txt - csv (StarCalc):44,34,76,1,,0,false,true,false,false,false,{self.sheet}'

    def find_output(self, expected):
        # libreoffice adds the sheet name when a sheet number is given
        found = list(expected.parent.glob('*.csv'))
        return found[0] if len(found) == 1 else expected


@register_converter
class HeifConverter(SubprocessConverter):
    _conversions = (('.jpeg', '.heic'),
                    ('.jpg',  '.heic'),
                    ('.png',  '.heic'),
                   )
    def build_command(self, target, src):
        return ['heif-convert', src, target]


@register_converter
class ImageMagickConverter(SubprocessConverter):
    _conversions = (
        ('.jpg', '.png'),
        ('.jpeg', '.png'),
        ('.png', '.jpg'),
        ('.png', '.jpeg'),
    )

    def build_command(self, target, src):
        # ImageMagick 7 deprecates `convert` in favour of `magick`
        tool = 'magick' if shutil.which('magick') else 'convert'
        options = []
        if pathlib.Path(target).suffix.lower() in ('.jpg', '.jpeg'):
            # JPEG has no transparency; without this, transparent areas turn black
            options = ['-background', 'white', '-flatten']
        return [tool, src, *options, target]

