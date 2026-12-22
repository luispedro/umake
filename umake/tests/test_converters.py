import pytest

from umake import converters as cs

def test_has_conversions():
    assert ('.pdf', '.doc') in cs.registry
    assert ('.pdf', '.docx') in cs.registry
    assert ('.pdf', '.pptx') in cs.registry
    assert ('.pdf', '.ppt') in cs.registry
    assert ('.pdf', '.svg') in cs.registry

    assert ('.jpeg', '.heic') in cs.registry

    assert ('.jpg', '.png') in cs.registry
    assert ('.png', '.jpg') in cs.registry
    assert ('.jpeg', '.png') in cs.registry
    assert ('.png', '.jpeg') in cs.registry
    assert ('.md', '.docx') in cs.registry
    assert ('.md', '.html') in cs.registry
    assert ('.docx', '.html') in cs.registry
    assert ('.pdf', '.md') in cs.registry

    assert ('.docx', '.pdf') not in cs.registry


def test_register_converter_returns_class():
    assert isinstance(cs.registry[('.pdf', '.svg')], cs.InkscapeConverter)
    assert isinstance(cs.registry[('.pdf', '.docx')], cs.LibreOfficeConverter)


def test_build_command_output_directory():
    cmd = cs.registry[('.pdf', '.docx')].build_command('/some/dir/report.pdf', '/some/dir/report.docx')
    assert cmd[cmd.index('--outdir') + 1] == '/some/dir'

    cmd = cs.registry[('.csv', '.xlsx')].build_command('/some/dir/table.csv', '/some/dir/table.xlsx')
    assert cmd[cmd.index('--outdir') + 1] == '/some/dir'

    cmd = cs.registry[('.pdf', '.tex')].build_command('/some/dir/report.pdf', '/some/dir/report.tex')
    assert cmd[cmd.index('-output-directory') + 1] == '/some/dir'


def test_xelatex_does_not_prompt():
    cmd = cs.registry[('.pdf', '.tex')].build_command('/some/dir/report.pdf', '/some/dir/report.tex')
    assert '-interaction=nonstopmode' in cmd
    assert '-halt-on-error' in cmd


def test_imagemagick_prefers_magick(monkeypatch):
    converter = cs.registry[('.jpg', '.png')]
    monkeypatch.setattr(cs.shutil, 'which', lambda name: f'/usr/bin/{name}')
    assert converter.build_command('a.jpg', 'a.png')[0] == 'magick'
    monkeypatch.setattr(cs.shutil, 'which', lambda name: None)
    assert converter.build_command('a.jpg', 'a.png')[0] == 'convert'


def test_imagemagick_flattens_only_jpeg():
    for target in ['a.jpg', 'a.jpeg', 'a.JPG']:
        cmd = cs.registry[('.jpg', '.png')].build_command(target, 'a.png')
        assert cmd[1:] == ['a.png', '-background', 'white', '-flatten', target]
    cmd = cs.registry[('.png', '.jpg')].build_command('a.png', 'a.jpg')
    assert cmd[1:] == ['a.jpg', 'a.png']


@pytest.mark.parametrize('target_suffix,src_suffix', sorted(cs.registry))
def test_build_command_uppercase_target(target_suffix, src_suffix):
    converter = cs.registry[(target_suffix, src_suffix)]
    assert converter.build_command('/some/dir/f' + target_suffix.upper(), '/some/dir/f' + src_suffix)


def _fake_tool(monkeypatch, output_suffix, fail=False):
    '''Replace external tools by one that writes f{output_suffix} to the output directory'''
    def fake_check_call(command):
        [outdir] = {part for arg in command for part in _umake_dirs(arg)}
        (outdir / f'f{output_suffix}').write_text('new')
        (outdir / 'f.log').write_text('log')
        if fail:
            raise cs.subprocess.CalledProcessError(1, command)
    monkeypatch.setattr(cs.subprocess, 'check_call', fake_check_call)


def _umake_dirs(arg):
    path = cs.pathlib.Path(arg)
    return [p for p in [path, *path.parents] if p.name.startswith('.umake-')]


@pytest.mark.parametrize('target_suffix,src_suffix', [
    ('.pdf', '.tex'), ('.pdf', '.docx'), ('.csv', '.xlsx'), ('.pdf', '.svg'), ('.png', '.svg')])
def test_uppercase_target_keeps_lowercase_sibling(tmp_path, monkeypatch, target_suffix, src_suffix):
    # these tools always write a lowercase suffix
    _fake_tool(monkeypatch, target_suffix)
    src = tmp_path / f'f{src_suffix}'
    src.write_text('')
    sibling = tmp_path / f'f{target_suffix}'
    sibling.write_text('old')
    if (tmp_path / sibling.name.upper()).exists():
        pytest.skip('case-insensitive filesystem')
    target = tmp_path / f'f{target_suffix.upper()}'
    cs.registry[(target_suffix, src_suffix)](target, src)
    assert target.read_text() == 'new'
    assert sibling.read_text() == 'old'
    assert {p.name for p in tmp_path.iterdir()} == {src.name, sibling.name, target.name}


def test_failure_keeps_existing_target(tmp_path, monkeypatch):
    _fake_tool(monkeypatch, '.pdf', fail=True)
    src = tmp_path / 'f.tex'
    src.write_text('')
    target = tmp_path / 'f.pdf'
    target.write_text('old')
    with pytest.raises(cs.subprocess.CalledProcessError):
        cs.registry[('.pdf', '.tex')](target, src)
    assert target.read_text() == 'old'
    assert {p.name for p in tmp_path.iterdir()} == {'f.tex', 'f.pdf'}


def test_symlinked_target_is_written_through(tmp_path, monkeypatch):
    _fake_tool(monkeypatch, '.pdf')
    (tmp_path / 'f.docx').write_text('')
    (tmp_path / 'real').write_text('old')
    target = tmp_path / 'f.pdf'
    target.symlink_to('real')
    cs.registry[('.pdf', '.docx')](target, tmp_path / 'f.docx')
    assert target.is_symlink()
    assert (tmp_path / 'real').read_text() == 'new'


def test_xelatex_creates_include_directories(tmp_path):
    src = tmp_path / 'f.tex'
    src.write_text(r'\include{chapters/intro} \include{../outside/x} \include{plain}')
    outdir = tmp_path / 'out'
    outdir.mkdir()
    cs.registry[('.pdf', '.tex')].prepare_output_directory(outdir, src)
    assert [p.name for p in outdir.iterdir()] == ['chapters']
    assert not (tmp_path / 'outside').exists()


def test_docx_to_markdown_extracts_media(tmp_path, monkeypatch):
    def fake_check_call(command, cwd):
        [media] = [arg.split('=')[1] for arg in command if arg.startswith('--extract-media=')]
        assert media == 'my_doc_media'
        (cwd / media / 'media').mkdir(parents=True)
        (cwd / media / 'media' / 'image1.png').write_text('new')
        (cwd / 'my doc.md').write_text('text')
    monkeypatch.setattr(cs.subprocess, 'check_call', fake_check_call)
    media = tmp_path / 'my_doc_media' / 'media'
    media.mkdir(parents=True)
    (media / 'image1.png').write_text('old')
    (media / 'unrelated.png').write_text('keep')
    cs.registry[('.md', '.docx')](tmp_path / 'my doc.md', tmp_path / 'my doc.docx')
    assert (tmp_path / 'my doc.md').read_text() == 'text'
    assert (media / 'image1.png').read_text() == 'new'
    assert (media / 'unrelated.png').read_text() == 'keep'


def _write_zip(path, member, content):
    with cs.zipfile.ZipFile(path, 'w') as z:
        z.writestr(member, content)


def test_list_sheets_xlsx(tmp_path):
    _write_zip(tmp_path / 'f.xlsx', 'xl/workbook.xml',
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheets><sheet name="First" sheetId="1"/><sheet name="A &amp; B" sheetId="2"/></sheets></workbook>')
    assert cs.list_sheets(tmp_path / 'f.xlsx') == ['First', 'A & B']


def test_list_sheets_ods(tmp_path):
    _write_zip(tmp_path / 'f.ods', 'content.xml',
        '<o:document-content xmlns:o="urn:oasis:names:tc:opendocument:xmlns:office:1.0"'
        ' xmlns:t="urn:oasis:names:tc:opendocument:xmlns:table:1.0"><o:body><o:spreadsheet>'
        '<t:table t:name="First" t:style-name="ta1"><t:table t:name="nested"/></t:table>'
        '<t:table t:name="Second"/></o:spreadsheet></o:body></o:document-content>')
    assert cs.list_sheets(tmp_path / 'f.ods') == ['First', 'Second']


def test_list_sheets_unknown(tmp_path):
    for name in ['f.xls', 'f.xlsx', 'f.ods']:
        (tmp_path / name).write_text('not a spreadsheet')
        assert cs.list_sheets(tmp_path / name) is None


def test_csv_output_with_sheet_name(tmp_path, monkeypatch):
    _fake_tool(monkeypatch, '-Second.csv')
    (tmp_path / 'f.xlsx').write_text('')
    cs.SpreadsheetToCsvConverter(sheet=2)(tmp_path / 'f.csv', tmp_path / 'f.xlsx')
    assert {p.name for p in tmp_path.iterdir()} == {'f.xlsx', 'f.csv'}
