"""US ticker search (routers/us_market.hint_symbols): Tencent smartbox answers captured on 2026-12-16. Search leaves
out over-the-counter tickers, whose quote pages the site cannot fill (Nasdaq: "Symbol not exists"). No network."""
import stubs
stubs.stub()

from routers import us_market as um  # noqa: E402

TOYOTA = 'v_hint="us~tm.n~Toyota~toyota~GP^us~tmh.am~toyota motor corporation adrhedged~*~GP^us~toyof.ps~toyota motor corp~*~GP"'
TENCENT = ('v_hint="us~tcehy.ps~Tencent~tencent~GP^us~tcmef.ps~tencent music entertainment group~*~GP'
           '^us~tctzf.ps~tencent holdings limited~*~GP^us~tme.n~tencent music entertainment group~*~GP"')
SONY = 'v_hint="us~sony.n~\\u7d22\\u5c3c~sn~GP^us~snejf.ps~sony group corporation~*~GP"'


def test_otc_tickers_are_left_out():
    assert um.hint_symbols(TOYOTA) == ["TM", "TMH"]
    assert um.hint_symbols(TENCENT) == ["TME"]
    assert um.hint_symbols(SONY) == ["SONY"]
    assert um.hint_symbols('v_hint="us~nsrgy.ps~nestle sa~*~GP"') == []
    assert um.hint_symbols('v_hint="us~abc.ob~old board~*~GP^us~xyz.pk~pink~*~GP"') == []


def test_exchange_listings_keep_their_order_and_dots():
    text = 'v_hint="us~brk.b.n~berkshire~*~GP^us~spy.am~spdr~*~ETF^us~aapl.oq~apple inc~*~GP^us~aapl.oq~apple~*~GP"'
    assert um.hint_symbols(text) == ["BRK.B", "SPY", "AAPL"]


def test_nothing_found():
    assert um.hint_symbols('v_hint="N";') == [] and um.hint_symbols("") == [] and um.hint_symbols(None) == []
