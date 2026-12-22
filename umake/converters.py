import pathlib
import shutil
import subprocess

registry = {}

def _rename_output(target, src):
    '''libreoffice and xelatex name their output after the source stem, and
    inkscape lowercases the suffix, so move it onto the target if the names differ (including `.pdf` vs `.PDF`)'''
    target = pathlib.Path(target).absolute()
    produced = target.with_name(pathlib.Path(src).stem + target.suffix.lower())
    if produced != target:
        produced.replace(target)

def register_converter(cls):
    cls.register(registry)
    return cls


class Converter:
    pass

class SubprocessConverter(Converter):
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

    def __call__(self, target, src):
        for command in self.commands(target, src):
            if not self.quiet:
                print(' '.join(map(str,command)))
            subprocess.check_call(command)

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

    def __call__(self, target, src):
        super().__call__(target, src)
        _rename_output(target, src)

@register_converter
class PandocConverter(SubprocessConverter):
    _conversions = (
        ('.docx', '.md'),
        ('.pdf', '.md'),
        ('.html', '.md'),
        ('.md', '.docx'),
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
        # run twice so cross-references and tables of contents are up to date
        return super().commands(target, src) * 2

    def __call__(self, target, src):
        super().__call__(target, src)
        _rename_output(target, src)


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

    def __call__(self, target, src):
        super().__call__(target, src)
        _rename_output(target, src)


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
        return [tool, src, target]

