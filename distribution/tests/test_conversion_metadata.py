"""Regression checks for uninterpreted NCC XML filter attributes."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ncc_to_md import Volume


class ConversionMetadataTests(unittest.TestCase):
    def setUp(self):
        test_root = ROOT / ".wrangler" / "metadata-tests"
        test_root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="conversion-", dir=test_root)
        self.work = Path(self.temp.name).resolve()
        self.assertEqual(self.work.parent, test_root.resolve())
        self.addCleanup(self.temp.cleanup)

    def volume(self, attributes):
        source = f'''<ncc-volume publishing-id="vol1" publishing-year="2025">
<title>Test volume</title><ncc-section num="A"><title>Governing Requirements</title>
<part id="part"><num>A7</num><title>United buildings</title>
<clause id="clause" {attributes}><sptc>A7G1</sptc><title>United buildings</title>
<content><p>This provision applies to Class 2 buildings.</p></content>
<clause-variation id="variation" state="NSW" type="REPLACE" num="A7G1" sptc="A7G1"
 building="Class 1b" climate="Climate zone 1">
<content><p>The NSW provision text remains available.</p></content>
</clause-variation></clause></part></ncc-section></ncc-volume>'''
        archive_path = self.work / "source.zip"
        with ZipFile(archive_path, "w") as archive:
            archive.writestr("contents.xml", source)
        return Volume(archive_path)

    def test_raw_values_are_preserved_without_becoming_applicability_claims(self):
        volume = self.volume('building="Class 1a,Class 10b" climate="Climate zone 8"')
        out, _ = volume.build(self.work / "output")
        text = "\n".join(path.read_text(encoding="utf-8") for path in (out / "parts").glob("*.md"))
        self.assertIn("This provision applies to Class 2 buildings.", text)
        self.assertIn("The NSW provision text remains available.", text)
        self.assertNotIn("XML building applicability", text)
        self.assertNotIn("XML climate applicability", text)
        self.assertNotIn("Class 1a", text)
        self.assertNotIn("Climate zone 8", text)
        metadata = json.loads((out / "source-metadata.json").read_text(encoding="utf-8"))
        self.assertIn("inclusion/exclusion semantics are unverified", metadata["notice"])
        records = {record["id"]: record for record in metadata["records"]}
        self.assertEqual(records["clause"]["attributes"], {"building": "Class 1a,Class 10b", "climate": "Climate zone 8"})
        self.assertEqual(records["clause"]["reference"], "A7G1")
        self.assertEqual(records["variation"]["state"], "NSW")
        self.assertEqual(records["variation"]["attributes"]["building"], "Class 1b")

    def test_absent_attributes_do_not_invent_applicability(self):
        volume = self.volume("")
        metadata = volume.source_metadata()
        self.assertFalse(any(record["id"] == "clause" for record in metadata["records"]))
        self.assertTrue(any(record["id"] == "variation" for record in metadata["records"]))

    def test_legacy_external_fragments_retain_raw_attributes(self):
        archive_path = self.work / "legacy.zip"
        with ZipFile(archive_path, "w") as archive:
            archive.writestr("XMLs/FlattenedFile.xml", '<map><topicset navtitle="Test"/></map>')
            archive.writestr("XMLs/clause.xml", '<clause id="external" building="Class 1a"><sptc>A7G1</sptc><title>Test</title></clause>')
        metadata = Volume(archive_path).source_metadata()
        self.assertEqual(len(metadata["records"]), 1)
        self.assertEqual(metadata["records"][0]["source_file"], "XMLs/clause.xml")
        self.assertEqual(metadata["records"][0]["attributes"], {"building": "Class 1a"})


if __name__ == "__main__":
    unittest.main()
