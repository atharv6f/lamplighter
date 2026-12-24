"""Which model files are found in the folders where apps keep them."""

from pathlib import Path

from lamplighter.adapters.model_files import (
    LM_STUDIO_FOLDERS,
    MODEL_FOLDERS,
    model_files,
    projector_of,
)
from lamplighter.ports import FoundModel
from tests.model_files.made_up_gguf import header, write

HUB = ".cache/huggingface/hub/models--maker--Made-Up-8B-GGUF"


def found(home: Path) -> dict[str, FoundModel]:
    return {model.label: model for model in model_files(home, MODEL_FOLDERS)}


def test_a_file_is_given_with_what_it_says(tmp_path: Path) -> None:
    path = write(tmp_path / LM_STUDIO_FOLDERS[0] / "maker/a/Made-Up-8B-Q4_K_M.gguf")
    assert model_files(tmp_path, MODEL_FOLDERS) == (
        FoundModel(
            name=str(path),
            label="Made Up 8B",
            size_bytes=path.stat().st_size,
            window=131_072,
            tools=True,
            on_this_mac=True,
            images=False,
        ),
    )


def test_every_app_s_folder_is_looked_in_and_no_other(tmp_path: Path) -> None:
    for number, folder in enumerate(MODEL_FOLDERS):
        write(tmp_path / folder / f"made-{number}.gguf")
    write(tmp_path / "Downloads" / "elsewhere.gguf")
    assert list(found(tmp_path)) == [f"Made {n}" for n in range(len(MODEL_FOLDERS))]


def test_a_file_that_two_revisions_link_to_is_given_once(tmp_path: Path) -> None:
    # Hugging Face's cache keeps the bytes once, and a link for each revision.
    blob = write(tmp_path / HUB / "blobs" / "0a1b")
    for revision in ("r1", "r2"):
        link = tmp_path / HUB / "snapshots" / revision / "Made-Up-8B-Q4_K_M.gguf"
        link.parent.mkdir(parents=True)
        link.symlink_to(blob)
    [model] = model_files(tmp_path, MODEL_FOLDERS)
    assert Path(model.name).parent.name == "r1"
    assert model.size_bytes == blob.stat().st_size


def test_a_model_in_parts_is_one_model_of_their_whole_size(tmp_path: Path) -> None:
    folder = tmp_path / MODEL_FOLDERS[0]
    parts = [write(folder / f"big-UD-Q4_K_M-0000{n}-of-00002.gguf") for n in (1, 2)]
    [model] = model_files(tmp_path, MODEL_FOLDERS)
    assert (model.name, model.label) == (str(parts[0]), "Big")
    assert model.size_bytes == 2 * parts[0].stat().st_size
    # Half a model cannot be run.
    parts[1].unlink()
    assert model_files(tmp_path, MODEL_FOLDERS) == ()


def test_a_table_in_a_later_part_is_noted(tmp_path: Path) -> None:
    table = 5 * 1024**3
    folder = tmp_path / MODEL_FOLDERS[0]
    write(folder / "big-00001-of-00002.gguf")
    second = folder / "big-00002-of-00002.gguf"
    raw = header(tensors={"per_layer_token_embd.weight": 0})
    second.write_bytes(raw)
    with second.open("r+b") as file:
        file.truncate(len(raw) + table)
    [model] = model_files(tmp_path, MODEL_FOLDERS)
    assert model.table_bytes == table


def test_the_label_leaves_out_which_part_a_file_is(tmp_path: Path) -> None:
    write(tmp_path / MODEL_FOLDERS[0] / "made-up-00001-of-00001.gguf")
    assert list(found(tmp_path)) == ["Made Up"]


def test_two_sizes_of_one_model_are_told_apart(tmp_path: Path) -> None:
    for name in ("Made-Up-8B-Q4_K_M", "Made-Up-8B-UD-Q8_K_XL", "other_9b-F16", "plain"):
        write(tmp_path / MODEL_FOLDERS[0] / f"{name}.gguf")
    assert list(found(tmp_path)) == [
        "Made Up 8B Q4_K_M",
        "Made Up 8B UD-Q8_K_XL",
        "Other 9B",
        "Plain",
    ]


def test_a_model_whose_template_has_no_tools_cannot_call_them(tmp_path: Path) -> None:
    folder = tmp_path / MODEL_FOLDERS[0]
    write(folder / "talker.gguf", {"tokenizer.chat_template": "{{ messages }}"})
    assert found(tmp_path)["Talker"].tools is False


def test_what_is_no_chat_model_is_left_out(tmp_path: Path) -> None:
    folder = tmp_path / MODEL_FOLDERS[0]
    write(folder / "mmproj-made.gguf", {"general.type": "mmproj"})
    write(folder / "whole.gguf.part")
    (folder / "broken.gguf").write_bytes(b"GGUF")
    (folder / "link.gguf").symlink_to(folder / "gone.gguf")
    assert model_files(tmp_path, MODEL_FOLDERS) == ()


def test_a_helper_beside_a_model_is_passed_over(tmp_path: Path) -> None:
    # Its header is that of the whole model, so only its name tells.
    folder = tmp_path / HUB / "snapshots" / "r1"
    write(folder / "MTP" / "mtp-Made-Up-8B-Q4_0.gguf")
    write(folder / "Made-Up-8B-MTP-Q4_K_M.gguf")
    assert list(found(tmp_path)) == ["Made Up 8B MTP"]


def test_a_model_sees_images_with_the_file_beside_it(tmp_path: Path) -> None:
    folder = tmp_path / MODEL_FOLDERS[0] / "maker" / "a"
    # Two sizes of one model see with the same file.
    model = write(folder / "Made-Up-8B-Q4_K_M.gguf")
    write(folder / "Made-Up-8B-Q8_0.gguf")
    write(folder / "Made-Up-8B-imatrix.gguf")
    assert projector_of(model) is None
    (folder / "mmproj-half.gguf.part").write_bytes(b"made up")
    assert projector_of(model) is None
    projector = write(folder / "mmproj-Made-Up-8B.gguf", {"general.type": "mmproj"})
    assert projector_of(model) == projector
    assert [each.images for each in found(tmp_path).values()] == [True, True]


def test_a_file_to_see_with_among_several_models_is_nobody_s(tmp_path: Path) -> None:
    # llama.cpp's old cache keeps every repository's files in one folder.
    folder = tmp_path / "Library/Caches/llama.cpp"
    model = write(folder / "Made-Up-8B-Q4_K_M.gguf")
    write(folder / "Other-9B-Q4_K_M.gguf")
    write(folder / "mmproj-Other-9B.gguf", {"general.type": "mmproj"})
    assert projector_of(model) is None


def test_a_model_whose_folder_is_gone_sees_nothing(tmp_path: Path) -> None:
    assert projector_of(tmp_path / "gone" / "made.gguf") is None
