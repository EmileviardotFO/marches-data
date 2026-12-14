import io
from collectors.firds import parse_xml
XML = b"""<?xml version="1.0"?><BizData xmlns="urn:iso:std:iso:20022:tech:xsd:head.003.001.01"><Pyld>
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:auth.017.001.02"><FinInstrmRptgRefDataRpt>
<RefData><FinInstrmGnlAttrbts><Id>FR0000121972</Id><FullNm>SCHNEIDER ELECTRIC SE</FullNm><ShrtNm>SCHNEIDER</ShrtNm><ClssfctnTp>ESVUFR</ClssfctnTp><NtnlCcy>EUR</NtnlCcy><CmmdtyDerivInd>false</CmmdtyDerivInd></FinInstrmGnlAttrbts>
<Issr>969500A1YF1XUYYXS284</Issr><TradgVnRltdAttrbts><Id>XPAR</Id><FrstTradDt>2000-01-01T00:00:00Z</FrstTradDt></TradgVnRltdAttrbts></RefData>
<RefData><FinInstrmGnlAttrbts><Id>FR0013508470</Id><FullNm>OAT 0.5 2040</FullNm><ClssfctnTp>DBFTFB</ClssfctnTp><NtnlCcy>EUR</NtnlCcy></FinInstrmGnlAttrbts>
<Issr>9695006J0AWHMYNZAL19</Issr><TradgVnRltdAttrbts><Id>XPAR</Id></TradgVnRltdAttrbts>
<DebtInstrmAttrbts><TtlIssdNmnlAmt Ccy="EUR">1000</TtlIssdNmnlAmt><MtrtyDt>2040-05-25</MtrtyDt><NmnlValPerUnit Ccy="EUR">1</NmnlValPerUnit><IntrstRate><Fxd>0.5</Fxd></IntrstRate></DebtInstrmAttrbts></RefData>
</FinInstrmRptgRefDataRpt></Document></Pyld></BizData>"""
def test_parse():
    rows = list(parse_xml(io.BytesIO(XML)))
    assert rows[0]["isin"] == "FR0000121972" and rows[0]["cfi"] == "ESVUFR" and rows[0]["issuer_lei"] == "969500A1YF1XUYYXS284" and rows[0]["venue_mic"] == "XPAR"
    assert rows[1]["maturity"] == "2040-05-25" and rows[1]["fixed_rate"] == "0.5"
