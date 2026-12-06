from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from vro_mcp.south_estonian_wordnet import SouthEstonianWordNet

SAMPLE_XML = """<?xml version='1.0' encoding='utf-8'?>
<LexicalResource xmlns:dc="http://purl.org/dc/elements/1.1/">
  <Lexicon id="lewn-vro" label="Võro WordNet" language="vro" license="https://creativecommons.org/licenses/by/4.0/" version="0.1.0">
    <LexicalEntry id="w-vro-1">
      <Lemma writtenForm="kiil" partOfSpeech="n" />
      <Sense id="s-vro-1-1" synset="vro-estwn-et-1-n" dc:source="eki_vms_dictionary" />
    </LexicalEntry>
    <LexicalEntry id="w-vro-2">
      <Lemma writtenForm="kõnõ" partOfSpeech="n" />
      <Sense id="s-vro-2-1" synset="vro-estwn-et-2-n" dc:source="corpus-attested" />
    </LexicalEntry>
    <Synset id="vro-estwn-et-1-n" ili="i1" partOfSpeech="n" dc:source="estwn-et-1-n">
      <Definition language="et">suhtlusvahend</Definition>
      <Definition language="en">a system of communication</Definition>
      <SynsetRelation relType="hypernym" target="vro-estwn-et-2-n" />
    </Synset>
    <Synset id="vro-estwn-et-2-n" ili="i2" partOfSpeech="n" dc:source="estwn-et-2-n">
      <Definition language="et">suhtlemine</Definition>
      <Definition language="en">communication</Definition>
      <SynsetRelation relType="hyponym" target="vro-estwn-et-1-n" />
    </Synset>
  </Lexicon>
  <Lexicon id="lewn-mulgi" label="Mulgi WordNet" language="mulgi" license="https://creativecommons.org/licenses/by/4.0/" version="0.1.0">
    <LexicalEntry id="w-mulgi-1">
      <Lemma writtenForm="kiil" partOfSpeech="n" />
      <Sense id="s-mulgi-1-1" synset="mulgi-estwn-et-1-n" dc:source="eki_vms_dictionary" />
    </LexicalEntry>
    <Synset id="mulgi-estwn-et-1-n" ili="i1" partOfSpeech="n" dc:source="estwn-et-1-n">
      <Definition language="et">suhtlusvahend</Definition>
      <Definition language="en">a system of communication</Definition>
    </Synset>
  </Lexicon>
</LexicalResource>
"""


class SouthEstonianWordNetTests(unittest.TestCase):
    def test_lookup_and_relations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            xml_path = Path(tmp) / "lewn-public.xml"
            xml_path.write_text(SAMPLE_XML, encoding="utf-8")
            wn = SouthEstonianWordNet(xml_path)
            self.assertTrue(wn.available())

            res = wn.lookup("kiil", "vro")
            self.assertEqual(res["total"], 1)
            sense = res["senses"][0]
            self.assertEqual(sense["synset_id"], "estwn-et-1-n")
            self.assertEqual(sense["ili"], "i1")
            self.assertEqual(sense["definitions"]["et"], "suhtlusvahend")
            self.assertEqual(sense["definitions"]["en"], "a system of communication")
            self.assertEqual(sense["other_varieties"], {"mulgi": ["kiil"]})

            rels = wn.relations("estwn-et-1-n", "vro")
            self.assertEqual(len(rels["relations"]["hypernym"]), 1)
            self.assertEqual(rels["relations"]["hypernym"][0]["lemmas"], ["kõnõ"])


if __name__ == "__main__":
    unittest.main()
