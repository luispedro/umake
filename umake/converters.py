import os
import pathlib
import re
import shutil
import subprocess
import tempfile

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
                    ('.csv', '.xlsx'),
                    ('.csv', '.xls'),
                    ('.csv', '.ods'),
                    ('.pdf', '.pptx'),
                    ('.pdf', '.ppt'),
                   )
    def build_command(self, target, src):
        suffix = pathlib.Path(target).suffix.lower()
        if suffix == '.pdf':
            to = 'pdf'
        elif suffix == '.csv':
            to = 'csv'
        else:
            raise NotImplementedError(f'LibreOfficeConverter: Conversion to {target} not implemented')
        return ['libreoffice',
                '--headless',
                '--convert-to', to,
                '--outdir', str(pathlib.Path(target).absolute().parent),
                src]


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

