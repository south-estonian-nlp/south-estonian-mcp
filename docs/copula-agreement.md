# Experimental copula agreement for Võro, Seto and Mulgi

This is the evidence for one of the 27 rules of `grammar_check`, in
`src/vro_mcp/grammar_rules.py`. The response code is `agreement`. It marks a
verb right after a personal pronoun when every reading of the verb is another
person. The span uses UTF-16 offsets.

| Variety | Attested forms and source |
| --- | --- |
| Mulgi | EKI's [Mulgi sõnaraamat, oleme](https://arhiiv.eki.ee/dict/mulgi/index.cgi?Q=olema) lists `oleme <olla, ole, (ta) om ~ oo ~ o>`. The Autumn 2013 issue of [Üitsainus Mulgimaa](https://www.mulgimaa.ee/userfiles/%C3%9Ctsainud-mulgimaa/Sygis-2013.pdf) includes `KAS SIA OLET MIIS?` and `mia ole`. The analyser uses the internal lemma `olema`. |
| Seto | Hagu and Pajusalu, [Seto keele teejuht, pp. 26–27](https://www.umakultuur.ee/_uploads/materjal/seto_keele_teejuht.pdf#page=26), give `ma olõ tulnu`, `tä om kotoh`, and `nimä’ omma’ kotoh`. The Setomaa newspaper unit `setomaa_newspaper_corpus_cc:seto-01-2012-vahtsot:s15` attests `sa olõt`. |

Unknown forms and competing readings of the verb keep the rule silent. Mulgi
`sa` and `sia` can also be nouns (`sia` "pig").

How many real errors it misses is not measured. When `divvun-checker`
and the `.zcheck` files are installed, `grammar_check` uses the native Divvun
version of the rules instead.
