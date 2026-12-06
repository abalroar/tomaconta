def test_home_bases_line_lists_published_competencias():
    from tabs.about import ATALHOS, html_bases, ultimas_bases

    bases = ultimas_bases()
    assert {rotulo for rotulo, _ in bases} >= {"IF.data", "COSIF 4010"}
    assert html_bases(bases).count("<li>") == len(bases)
    assert html_bases([]) == ""
    assert len({nome for _, nome in ATALHOS}) == len(ATALHOS)
