import json


def test_studio_translations_are_written_into_the_mod(tmp_path):
    from modstudio.core import translations
    from modstudio.core.elements import ItemElement
    from modstudio.core.settings import Settings
    from modstudio.core.workspace import Project, Workspace

    root = tmp_path / "mm"
    ws = Workspace.create(root, Project("mm", "M", "com.example.mm", "1.21.1", "fabric"), Settings(),
                          install_wrapper=False)
    ws.element_store.save(ItemElement("ruby", "Ruby"))
    table = translations.load_studio(ws.project, ws.element_store)
    assert table.english["item.mm.ruby"] == ("Item", "Ruby")
    table.add_language("es_es")
    table.set("es_es", "item.mm.ruby", "Rubí")
    assert table.missing("es_es") == 1  # the creative tab name
    translations.save_studio(table, ws.element_store)
    ws.regenerate(Settings())
    lang = root / "src/main/resources/assets/mm/lang/es_es.json"
    assert json.loads(lang.read_text(encoding="utf-8")) == {"item.mm.ruby": "Rubí"}
    table.remove_language("es_es")
    translations.save_studio(table, ws.element_store)
    ws.regenerate(Settings())
    assert not lang.exists()


def test_imported_translations_edit_lang_files(tmp_path):
    from modstudio.core import translations

    lang = tmp_path / "src/main/resources/assets/x/lang"
    lang.mkdir(parents=True)
    (lang / "en_us.json").write_text(json.dumps({"item.x.a": "Apple", "block.x.b": "Box"}))
    (lang / "de_de.json").write_text(json.dumps({"item.x.a": "Apfel", "other.key": "keep"}))
    table = translations.load_imported(tmp_path, "x")
    assert table.languages == ["de_de"] and table.missing("de_de") == 1
    table.set("de_de", "block.x.b", "Kiste")
    table.add_language("fr_fr")
    table.set("fr_fr", "item.x.a", "Pomme")
    translations.save_imported(table, tmp_path, "x")
    assert json.loads((lang / "de_de.json").read_text()) == {"item.x.a": "Apfel", "other.key": "keep",
                                                            "block.x.b": "Kiste"}
    assert json.loads((lang / "fr_fr.json").read_text()) == {"item.x.a": "Pomme"}
