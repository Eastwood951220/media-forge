// @vitest-environment happy-dom
import { describe, expect, it } from 'vitest'
import { inspectForumPage } from './forumProbe'
const credit = 'https://www.sehuatang.org/home.php?mod=spacecp&ac=credit&showcredit=1'
const header = '<div id="um"><a href="home.php?mod=space&uid=42">用户</a>积分: 0 用户组: Lv4</div>'
const balances = '<div id="ct"><ul class="creditl"><li>金钱: 785</li><li>积分: 90</li></ul></div>'
const row = '<table><tr><td>积分规则</td><td>金钱 <span>+1</span></td><td></td><td>2026-12-18 08:50</td></tr></table>'
const doc = (html: string, title = '') => new DOMParser().parseFromString(`<title>${title}</title>${html}`, 'text/html')
const inspect = (html: string, url = credit, title = '') => inspectForumPage(doc(html,title),url,'2026-12-18')
describe('forum browser probe', () => {
  it('checks balances and same-day credit without asserting a new award', () => {
    expect(inspect(balances + row)).toMatchObject({ state:'authenticated', dailyCredit: true, replyAvailable:false })
    expect(inspect(balances + row.replace('2026-12-18','2026-12-17')).dailyCredit).toBe(false)
    expect(inspect(balances + row.replace('+1','+10')).dailyCredit).toBe(false)
  })
  it('accepts authenticated account header with zero points', () => {
    expect(inspect(header,'https://www.sehuatang.net/').state).toBe('authenticated')
  })
  it('stops on verification even if copied account evidence exists', () => {
    const r=inspect(header+balances+row+'<form id="challenge-form"></form>')
    expect(r).toMatchObject({state:'needs_attention',dailyCredit:false,replyAvailable:false})
    expect(inspect(header,credit,'Just a moment...').state).toBe('needs_attention')
  })
  it('does not trust arbitrary content, login forms, or external redirects', () => {
    expect(inspect('<p>金钱: 785 积分: 90</p>').state).toBe('unknown')
    expect(inspect('<form><input name="password"></form>'+balances).state).toBe('needs_attention')
    expect(inspect(header,'https://evil.example/').state).toBe('unsupported')
  })
  it('checks reply form without submitting or marking post success', () => {
    const html=header+'<form id="fastpostform"><input name="formhash" value="secret"><textarea name="message"></textarea><button id="fastpostsubmit">回复</button></form>'
    expect(inspect(html,'https://www.sehuatang.org/forum.php?mod=viewthread&tid=42')).toMatchObject({state:'authenticated',replyAvailable:true,dailyCredit:false})
    expect(inspect(html,credit).replyAvailable).toBe(false)
  })
})
