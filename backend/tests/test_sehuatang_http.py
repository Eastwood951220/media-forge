import pytest
import httpx
from backend.app.modules.sehuatang.adapters.urls import validate_target,normalize_board,public_addresses
from backend.app.modules.sehuatang.adapters.site import SehuatangSite
from backend.app.modules.sehuatang.types import SessionData,Topic

BASE='https://www.sehuatang.net'


@pytest.mark.parametrize('url',['http://www.sehuatang.net/','https://evil.test/','https://127.0.0.1/','https://[::1]/','https://user@www.sehuatang.net/','https://www.sehuatang.net:123/','https://www.sehuatang.org/'])
def test_rejects_unsafe_targets(url):
    with pytest.raises(ValueError):validate_target(url,BASE)


def test_dns_private_and_rebinding_pinned(monkeypatch):
    monkeypatch.setattr('socket.getaddrinfo',lambda *a,**kw:[(2,1,6,'',('10.0.0.1',443))])
    with pytest.raises(ValueError):public_addresses('www.sehuatang.net')


def test_first_page_only_redirect_validation_and_unverified_writes(monkeypatch):
    seen=[]
    def handler(request):
        seen.append(str(request.url))
        if request.url.path=='/forum.php':return httpx.Response(200,text='<input name="password">')
        return httpx.Response(302,headers={'location':'https://evil.test/'})
    site=SehuatangSite(BASE,transport=httpx.MockTransport(handler))
    session=SessionData([], 'test-agent')
    assert site.list_topics(session,['103','104'])==[]
    assert len(seen)==2 and all('page=1' in x for x in seen)
    assert site.reply(session,Topic('2','103',BASE+'/forum.php?mod=viewthread&tid=2','x'),'test').state=='needs_attention'
    assert len(seen)==2
    with pytest.raises(ValueError):site.test_session(session)
    assert normalize_board(BASE+'/forum.php?mod=forumdisplay&fid=103',BASE)=='103'
