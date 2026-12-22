import shlex

import pytest

from umake.main import main, parse_args


def test_no_arguments_exits():
    with pytest.raises(SystemExit):
        parse_args([])


def test_parse_target():
    args = parse_args(['file.pdf'])
    assert [t.name for t in args.targets] == ['file.pdf']


def test_supports_without_target():
    args = parse_args(['--supports', 'docx', 'pdf'])
    assert args.targets == []
    assert args.supports == ['docx', 'pdf']


def test_no_suffix(capsys):
    assert main(['Makefile']) == 1
    assert 'no suffix' in capsys.readouterr().err


def test_candidate_selection_rejects_bad_input(tmp_path, monkeypatch):
    from umake import converters as cs
    (tmp_path / 'doc.md').write_text('')
    (tmp_path / 'doc.docx').write_text('')
    converted = []
    class FakeConverter(cs.Converter):
        def __call__(self, target, src):
            converted.append(src)
    monkeypatch.setitem(cs.registry, ('.pdf', '.md'), FakeConverter())
    monkeypatch.setitem(cs.registry, ('.pdf', '.docx'), FakeConverter())
    answers = iter(['not a number', '7', '-1', '0'])
    monkeypatch.setattr('builtins.input', lambda prompt='': next(answers))
    monkeypatch.chdir(tmp_path)
    main(['doc.pdf'])
    assert len(converted) == 1


def _install_fake_pdf_converter(tmp_path, monkeypatch, command=None, src_name='doc.md'):
    from umake import converters as cs
    (tmp_path / src_name).write_text('')
    class FakeTool(cs.SubprocessConverter):
        def build_command(self, target, src):
            return command or ['cp', src, target]
    monkeypatch.setitem(cs.registry, ('.pdf', '.md'), FakeTool())
    monkeypatch.chdir(tmp_path)


def test_converter_success_returns_zero(tmp_path, monkeypatch):
    _install_fake_pdf_converter(tmp_path, monkeypatch)
    assert main(['doc.pdf']) == 0


def test_converter_not_installed(tmp_path, monkeypatch, capsys):
    _install_fake_pdf_converter(tmp_path, monkeypatch, ['this-command-does-not-exist'])
    assert main(['doc.pdf']) == 1
    assert 'this-command-does-not-exist: not found' in capsys.readouterr().err


def test_converter_error(tmp_path, monkeypatch, capsys):
    _install_fake_pdf_converter(tmp_path, monkeypatch, ['false'])
    assert main(['doc.pdf']) == 1
    assert 'exited with status 1' in capsys.readouterr().err


def test_extension_matching_case_insensitive(tmp_path, monkeypatch):
    _install_fake_pdf_converter(tmp_path, monkeypatch, src_name='doc.MD')
    assert main(['doc.pdf']) == 0
    assert main(['doc.PDF']) == 0


def test_supports_case_insensitive(capsys):
    assert main(['--supports', 'DOCX', 'PDF']) == 0


def test_list(capsys):
    assert main(['--list']) == 0
    out = capsys.readouterr().out
    assert 'docx -> pdf' in out
    assert 'svg -> png' in out


def test_output_not_created(tmp_path, monkeypatch, capsys):
    _install_fake_pdf_converter(tmp_path, monkeypatch, ['true'])
    assert main(['doc.pdf']) == 1
    assert 'did not produce any output' in capsys.readouterr().err


def test_missing_output_keeps_existing_target(tmp_path, monkeypatch, capsys):
    _install_fake_pdf_converter(tmp_path, monkeypatch, ['true'])
    (tmp_path / 'doc.pdf').write_text('old')
    assert main(['--force', 'doc.pdf']) == 1
    assert 'did not produce any output' in capsys.readouterr().err
    assert (tmp_path / 'doc.pdf').read_text() == 'old'


def test_force_overwrites(tmp_path, monkeypatch):
    _install_fake_pdf_converter(tmp_path, monkeypatch)
    (tmp_path / 'doc.pdf').write_text('old')
    assert main(['--force', 'doc.pdf']) == 0
    assert (tmp_path / 'doc.pdf').read_text() == ''


def test_supports_leading_dots():
    assert main(['--supports', '.docx', '.pdf']) == 0
    assert main(['--supports', '.pdf', '.docx']) == 1


def _raise_eof(prompt=''):
    raise EOFError


def test_missing_directory(tmp_path, capsys):
    assert main([str(tmp_path / 'missing' / 'doc.pdf')]) == 1
    assert 'does not exist' in capsys.readouterr().err


def test_eof_at_candidate_prompt(tmp_path, monkeypatch, capsys):
    _install_fake_pdf_converter(tmp_path, monkeypatch)
    (tmp_path / 'doc.docx').write_text('')
    monkeypatch.setattr('builtins.input', _raise_eof)
    assert main(['doc.pdf']) == 1
    assert 'No source file selected' in capsys.readouterr().err


def test_eof_at_overwrite_prompt(tmp_path, monkeypatch, capsys):
    _install_fake_pdf_converter(tmp_path, monkeypatch)
    (tmp_path / 'doc.pdf').write_text('old')
    monkeypatch.setattr('builtins.input', _raise_eof)
    assert main(['doc.pdf']) == 1
    assert (tmp_path / 'doc.pdf').read_text() == 'old'
    assert '--force' in capsys.readouterr().err


def test_dots_in_name(tmp_path, monkeypatch, recwarn):
    _install_fake_pdf_converter(tmp_path, monkeypatch, src_name='doc.v2.md')
    assert main(['doc.v2.pdf']) == 0
    assert len(recwarn) == 0


def test_candidates_are_sorted_files(tmp_path, monkeypatch, capsys):
    _install_fake_pdf_converter(tmp_path, monkeypatch)
    for name in ['doc.tex', 'doc.docx', 'doc.svg']:
        (tmp_path / name).write_text('')
    (tmp_path / 'doc.odt').mkdir()
    monkeypatch.setattr('builtins.input', lambda prompt='': '1')
    assert main(['doc.pdf']) == 0
    listed = [line.rsplit('/', 1)[-1] for line in capsys.readouterr().out.splitlines() if line.startswith('[')]
    assert listed == ['doc.docx', 'doc.md', 'doc.svg', 'doc.tex']


@pytest.mark.parametrize('answer,expected', [('y', ''), ('Y', ''), ('n', 'old'), ('', 'old')])
def test_overwrite_prompt(tmp_path, monkeypatch, answer, expected):
    _install_fake_pdf_converter(tmp_path, monkeypatch)
    (tmp_path / 'doc.pdf').write_text('old')
    prompts = []
    def fake_input(prompt=''):
        prompts.append(prompt)
        return answer
    monkeypatch.setattr('builtins.input', fake_input)
    assert main(['doc.pdf']) == 0
    assert prompts == ['Do you want to overwrite it? [y/N] ']
    assert (tmp_path / 'doc.pdf').read_text() == expected


@pytest.mark.parametrize('ext', ['md', '.md', 'MD'])
def test_from_selects_candidate(tmp_path, monkeypatch, ext):
    _install_fake_pdf_converter(tmp_path, monkeypatch)
    (tmp_path / 'doc.docx').write_text('')
    monkeypatch.setattr('builtins.input', _raise_eof)
    assert main(['--from', ext, 'doc.pdf']) == 0


def test_from_without_match(tmp_path, monkeypatch, capsys):
    _install_fake_pdf_converter(tmp_path, monkeypatch)
    assert main(['--from', 'docx', 'doc.pdf']) == 1
    assert 'No candidates found' in capsys.readouterr().err


def test_dry_run(tmp_path, monkeypatch, capsys):
    _install_fake_pdf_converter(tmp_path, monkeypatch, src_name='my doc.md')
    (tmp_path / 'my doc.pdf').write_text('old')
    monkeypatch.setattr('builtins.input', _raise_eof)
    assert main(['--dry-run', 'my doc.pdf']) == 0
    assert (tmp_path / 'my doc.pdf').read_text() == 'old'
    assert shlex.split(capsys.readouterr().out) == ['cp', str(tmp_path / 'my doc.md'), 'my doc.pdf']


def test_dry_run_shows_every_command(tmp_path, capsys):
    (tmp_path / 'doc.tex').write_text('')
    assert main(['--dry-run', str(tmp_path / 'doc.pdf')]) == 0
    assert capsys.readouterr().out.count('xelatex') == 3


def test_multiple_targets(tmp_path, monkeypatch):
    _install_fake_pdf_converter(tmp_path, monkeypatch)
    (tmp_path / 'other.md').write_text('')
    assert main(['doc.pdf', 'other.pdf']) == 0
    assert (tmp_path / 'doc.pdf').exists()
    assert (tmp_path / 'other.pdf').exists()


def test_multiple_targets_continue_after_failure(tmp_path, monkeypatch, capsys):
    _install_fake_pdf_converter(tmp_path, monkeypatch)
    assert main(['missing.pdf', 'doc.pdf']) == 1
    assert (tmp_path / 'doc.pdf').exists()
    assert 'No candidates found for missing.pdf' in capsys.readouterr().err


def test_existing_media_directory_prompts(tmp_path, monkeypatch, capsys):
    (tmp_path / 'doc.docx').write_text('')
    (tmp_path / 'doc_media').mkdir()
    monkeypatch.setattr('builtins.input', _raise_eof)
    assert main([str(tmp_path / 'doc.md')]) == 1
    assert 'doc_media already exists' in capsys.readouterr().out
    assert not (tmp_path / 'doc.md').exists()


def _spreadsheet_filter(tmp_path, monkeypatch, capsys, sheets, args=(), answer=None):
    '''Return exit status, the filter passed to libreoffice (if any), and stderr'''
    from umake import converters as cs
    (tmp_path / 'doc.xlsx').write_text('')
    monkeypatch.setattr(cs, 'list_sheets', lambda path: sheets)
    monkeypatch.setattr('builtins.input', _raise_eof if answer is None else lambda prompt='': answer)
    status = main(['--dry-run', *args, str(tmp_path / 'doc.csv')])
    captured = capsys.readouterr()
    command = shlex.split(captured.out.splitlines()[-1]) if status == 0 else None
    return status, command and command[command.index('--convert-to') + 1], captured.err


def test_single_sheet_does_not_prompt(tmp_path, monkeypatch, capsys):
    assert _spreadsheet_filter(tmp_path, monkeypatch, capsys, ['A']) == (0, 'csv', '')


def test_multiple_sheets_prompt(tmp_path, monkeypatch, capsys):
    status, out_filter, _ = _spreadsheet_filter(tmp_path, monkeypatch, capsys, ['A', 'B'], answer='2')
    assert status == 0
    assert out_filter.endswith(',2')


def test_multiple_sheets_without_input(tmp_path, monkeypatch, capsys):
    status, _, err = _spreadsheet_filter(tmp_path, monkeypatch, capsys, ['A', 'B'])
    assert status == 1
    assert '--sheet' in err


# a name takes precedence over a number
@pytest.mark.parametrize('sheet,expected', [('B', 2), ('1', 3), ('2', 2)])
def test_sheet_option(tmp_path, monkeypatch, capsys, sheet, expected):
    status, out_filter, _ = _spreadsheet_filter(
        tmp_path, monkeypatch, capsys, ['A', 'B', '1'], ['--sheet', sheet])
    assert status == 0
    assert out_filter.endswith(f',{expected}')


@pytest.mark.parametrize('sheet', ['C', '0', '3'])
def test_sheet_option_without_match(tmp_path, monkeypatch, capsys, sheet):
    status, _, err = _spreadsheet_filter(tmp_path, monkeypatch, capsys, ['A', 'B'], ['--sheet', sheet])
    assert status == 1
    assert 'available: A, B' in err


def test_unknown_sheets(tmp_path, monkeypatch, capsys):
    status, out_filter, err = _spreadsheet_filter(tmp_path, monkeypatch, capsys, None)
    assert (status, out_filter) == (0, 'csv')
    assert 'Warning' in err
    status, out_filter, _ = _spreadsheet_filter(tmp_path, monkeypatch, capsys, None, ['--sheet', '2'])
    assert status == 0
    assert out_filter.endswith(',2')
