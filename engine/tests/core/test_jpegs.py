"""A JPEG's pieces: its segments, the XMP, ISO 21496-1 and MPF an Ultra HDR JPEG keeps, and an
Ultra HDR JPEG put together, read back by Mado and by Pillow's own MPO reader."""

import io

import numpy as np
import pytest
from PIL import Image
from PIL.MpoImagePlugin import MpoImageFile

from mado.core.gainmap import (
    Channel,
    Info,
    container_length,
    from_iso,
    from_xmp,
    iso_version_only,
    xmp_version,
)
from mado.core.jpegs import (
    JpegError,
    head,
    names_a_place,
    names_someone,
    segment,
    segments,
    ultra_hdr,
    with_segments,
    without_hdr,
)
from tests.drawn import picture

INFO = Info((Channel(0.0, 2.5, 1.0, 1 / 64, 1 / 64),), 0.0, 2.5)


def jpeg(image: Image.Image, **options: object) -> bytes:
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=90, **options)
    return out.getvalue()


def gain_map(size: tuple[int, int]) -> bytes:
    values = np.tile(np.linspace(0, 255, size[0], dtype=np.uint8), (size[1], 1))
    return jpeg(Image.fromarray(values, "L"))


def test_its_segments_up_to_its_picture() -> None:
    data = jpeg(picture((64, 48)))
    found = list(segments(data))
    assert found[-1].marker == 0xDA  # the start of scan, last
    assert all(each.end <= len(data) for each in found)


def test_not_a_jpeg() -> None:
    with pytest.raises(JpegError, match="doesn't start"):
        list(segments(b"\x89PNG\r\n\x1a\n"))


def test_an_ordinary_jpeg_has_no_parts() -> None:
    found = head(jpeg(picture((64, 48))))
    assert found.xmp is None
    assert found.iso is None
    assert found.parts == ()
    assert found.whole


def test_a_head_cut_short_says_so() -> None:
    data = jpeg(picture((64, 48)), exif=Image.Exif().tobytes(), icc_profile=bytes(3000))
    assert not head(data[:200]).whole


class TestUltraHdr:
    def made(self, **options: object) -> tuple[bytes, bytes, bytes]:
        first = jpeg(picture((160, 120)), **options)
        second = gain_map((40, 30))
        return ultra_hdr(first, second, INFO), first, second

    def test_pillows_mpo_reader_finds_both_pictures(self) -> None:
        data, _first, second = self.made()
        with Image.open(io.BytesIO(data)) as plain:
            assert plain.format == "JPEG"  # Pillow opens Ultra HDR as its picture alone
        # Its MPO reader, asked directly, reads the MPF as Mado wrote it.
        with MpoImageFile(io.BytesIO(data)) as opened:
            assert getattr(opened, "n_frames", 1) == 2
            assert opened.size == (160, 120)
            opened.seek(1)
            assert opened.size == (40, 30)
            assert opened.mode == "L"
            with Image.open(io.BytesIO(second)) as alone:
                assert np.array_equal(np.asarray(opened), np.asarray(alone))

    def test_mados_reader_finds_the_gain_map_and_its_numbers(self) -> None:
        data, _first, _second = self.made()
        primary = head(data)
        assert primary.xmp is not None
        assert xmp_version(primary.xmp) == "1.0"
        assert primary.iso is not None
        assert iso_version_only(primary.iso)
        assert len(primary.parts) == 2
        found = primary.parts[1]
        assert data[found.start : found.start + 2] == b"\xff\xd8"
        assert found.start + found.length == len(data)  # right after the picture
        assert container_length(primary.xmp) == found.length
        assert primary.parts[0].length == found.start  # the picture is all before it
        own = head(data[found.start :])
        assert own.xmp is not None
        assert own.iso is not None
        assert from_xmp(own.xmp) == INFO
        assert from_iso(own.iso) == INFO

    def test_the_picture_keeps_its_exif_and_colours(self) -> None:
        exif = Image.Exif()
        exif[0x010F] = "Lumen"
        profile = b"made-up colour profile, as Pillow only carries it"
        data, _first, _second = self.made(exif=exif.tobytes(), icc_profile=profile)
        with Image.open(io.BytesIO(data)) as opened:
            assert opened.getexif()[0x010F] == "Lumen"
            assert opened.info.get("icc_profile") == profile
        found = list(segments(data))
        assert found[0].marker in (0xE0, 0xE1)  # JFIF or EXIF first, as they were

    def test_an_old_gain_maps_own_pieces_go(self) -> None:
        once, _first, _second = self.made()
        again = ultra_hdr(once[: head(once).parts[1].start], gain_map((40, 30)), INFO)
        assert len(head(again).parts) == 2
        xmps = [
            each
            for each in segments(again)
            if again[each.payload].startswith(b"http://ns.adobe.com/xap/1.0/\x00")
        ]
        assert len(xmps) == 1


def test_segments_go_after_the_apps() -> None:
    data = jpeg(picture((32, 24)), exif=Image.Exif().tobytes())
    added = with_segments(data, segment(0xE2, b"made-up piece"))
    markers = [each.marker for each in segments(added)]
    assert markers.index(0xE2) < markers.index(0xDB)  # before the tables
    assert markers[0] in (0xE0, 0xE1)
    assert without_hdr(added) == added  # not an HDR piece: kept


def test_a_segment_too_big() -> None:
    with pytest.raises(JpegError, match="too big"):
        segment(0xE1, bytes(70000))


XMP = b"http://ns.adobe.com/xap/1.0/\x00"


def _with_xmp(data: bytes, packet: bytes) -> bytes:
    return with_segments(data, segment(0xE1, XMP + packet))


class TestWhereItWasTaken:
    """What a picture made by Save leaves out unless the owner keeps where it was taken: GPS, in
    its EXIF or its XMP, and a place's name in its XMP or its IPTC; and whatever follows its
    picture, as a picture made writes none of it."""

    def test_a_jpeg_saying_nothing_of_where_names_no_place(self) -> None:
        camera = Image.Exif()
        camera[0x010F], camera[0x0110] = "Lumen", "X100"
        assert not names_a_place(jpeg(picture((32, 24))))
        assert not names_a_place(jpeg(picture((32, 24)), exif=camera.tobytes()))

    def test_gps_in_its_exif_names_one(self) -> None:
        described = Image.Exif()
        described.get_ifd(0x8825).update(
            {1: "S", 2: (33.0, 55.0, 0.0), 3: "E", 4: (18.0, 25.0, 0.0)}
        )
        assert names_a_place(jpeg(picture((32, 24)), exif=described.tobytes()))

    def test_gps_saying_only_its_own_version_names_none(self) -> None:
        # A camera with its GPS off writes the version alone: nothing of where.
        described = Image.Exif()
        described.get_ifd(0x8825)[0] = b"\x02\x03\x00\x00"
        assert not names_a_place(jpeg(picture((32, 24)), exif=described.tobytes()))

    def test_gps_or_a_places_name_in_its_xmp_names_one(self) -> None:
        plain = jpeg(picture((32, 24)))
        for said in (
            b'<rdf:Description exif:GPSLatitude="33,55.0S" exif:GPSLongitude="18,25.0E"/>',
            b'<rdf:Description photoshop:City="Harbourtown"/>',
            b"<Iptc4xmpCore:Location>Old pier</Iptc4xmpCore:Location>",
            b'<rdf:Description photoshop:Country="Nowhereland"/>',
            b'<rdf:Description drone:GpsLatitude="-33.91"/>',  # a drone maker's own spelling
        ):
            assert names_a_place(_with_xmp(plain, said)), said

    def test_an_hdr_photos_own_xmp_names_none(self) -> None:
        # Its gain map, the second picture after its own, is read as it is: it says nothing.
        data = ultra_hdr(jpeg(picture((160, 120))), gain_map((40, 30)), INFO)
        assert not names_a_place(data)
        assert not names_a_place(jpeg(picture((32, 24))) + bytes(64))  # padding after it

    def test_a_second_picture_after_it_is_read_too(self) -> None:
        described = Image.Exif()
        described.get_ifd(0x8825).update({2: (33.0, 55.0, 0.0), 4: (18.0, 25.0, 0.0)})
        other_eye = jpeg(picture((32, 24)), exif=described.tobytes())
        assert names_a_place(jpeg(picture((32, 24))) + other_eye)

    def test_a_motion_photos_video_after_it_may_name_one(self) -> None:
        # A phone's video after its picture keeps where it was shot, as Mado can't read.
        video = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + bytes(32)
        assert names_a_place(jpeg(picture((32, 24))) + video)

    def test_iptcs_fields_name_places(self) -> None:
        city = b"\x1c\x02\x5a\x00\x0bHarbourtown"
        resource = b"8BIM\x04\x04\x00\x00" + len(city).to_bytes(4, "big") + city
        data = with_segments(
            jpeg(picture((32, 24))), segment(0xED, b"Photoshop 3.0\x00" + resource)
        )
        assert names_a_place(data)

    def test_a_damaged_exif_may_name_one(self) -> None:
        # What can't be read can't be said to name no place: Save makes the picture again.
        data = with_segments(jpeg(picture((32, 24))), segment(0xE1, b"Exif\x00\x00not a TIFF"))
        assert names_a_place(data)


class TestWhoIsInIt:
    """Who's in a picture, by name, as Save never writes into one: a face region's name another
    app wrote into its XMP, and IPTC's persons shown, in it or a second picture after it."""

    def test_a_jpeg_without_face_tags_names_no_one(self) -> None:
        assert not names_someone(jpeg(picture((32, 24))))
        assert not names_someone(ultra_hdr(jpeg(picture((160, 120))), gain_map((40, 30)), INFO))
        video = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + bytes(32)
        assert not names_someone(jpeg(picture((32, 24))) + video)  # a video says no name

    def test_a_face_region_without_a_name_names_no_one(self) -> None:
        # As a phone writes the faces it found: where they are, never who.
        unnamed = (
            b'<mwg-rs:Regions rdf:parseType="Resource"><mwg-rs:RegionList><rdf:Bag><rdf:li'
            b' mwg-rs:Type="Face"/></rdf:Bag></mwg-rs:RegionList></mwg-rs:Regions>'
        )
        assert not names_someone(_with_xmp(jpeg(picture((32, 24))), unnamed))

    def test_a_face_regions_name_and_persons_shown_name_someone(self) -> None:
        plain = jpeg(picture((32, 24)))
        for said in (
            b'<mwg-rs:RegionList><rdf:Bag><rdf:li mwg-rs:Name="Ana" mwg-rs:Type="Face"/>'
            b"</rdf:Bag></mwg-rs:RegionList>",
            b'<MP:RegionInfo><MPRI:Regions><rdf:Bag><rdf:li MPReg:PersonDisplayName="Ana"/>'
            b"</rdf:Bag></MPRI:Regions></MP:RegionInfo>",
            b"<Iptc4xmpExt:PersonInImage><rdf:Bag><rdf:li>Ana</rdf:li></rdf:Bag>"
            b"</Iptc4xmpExt:PersonInImage>",
        ):
            assert names_someone(_with_xmp(plain, said)), said
        tagged = _with_xmp(plain, b'<Iptc4xmpExt:PersonInImage rdf:resource="Ana"/>')
        assert names_someone(plain + tagged)  # in a second picture after it
