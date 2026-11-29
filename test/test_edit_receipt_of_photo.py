"""--edit-receipt PHOTO: the labelled receipt of that photo, without the
list to choose from.  Invented paths only."""

from types import SimpleNamespace

import pytest
from hledger_config.arg_parser import create_arg_parser

from hledger_preprocessor.management import helper


def _receipt(first: str, *more: str):
    return SimpleNamespace(
        raw_img_filepath=first, raw_img_filepaths=[first, *more]
    )


def test_the_option_takes_a_photo_or_nothing():
    parser = create_arg_parser()
    assert parser.parse_args([]).edit_receipt is False
    assert parser.parse_args(["--edit-receipt"]).edit_receipt is True
    assert (
        parser.parse_args(["--edit-receipt", "/p/a.jpg"]).edit_receipt
        == "/p/a.jpg"
    )
    assert parser.parse_args(["-e", "-c", "x.yaml"]).edit_receipt is True


def test_the_receipt_is_found_by_any_of_its_photos():
    one = _receipt("/photos/a.jpg")
    two = _receipt("/photos/b.jpg", "/photos/b2.jpg")
    find = helper.receipt_of_photo
    assert find(receipts=[one, two], photo="/photos/a.jpg") is one
    assert find(receipts=[one, two], photo="/photos/b2.jpg") is two
    assert find(receipts=[one, two], photo="/photos/../photos/b.jpg") is two
    with pytest.raises(SystemExit, match="No labelled receipt"):
        find(receipts=[one, two], photo="/photos/c.jpg")
