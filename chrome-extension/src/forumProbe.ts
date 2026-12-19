export type ForumProbeResult = {
  state: 'authenticated' | 'needs_attention' | 'unknown' | 'unsupported'
  dailyCredit: boolean
  replyAvailable: boolean
}

// Kept self-contained because Chrome executes a serialized function in the tab.
export function inspectForumPage(
  doc: Document = document,
  rawUrl: string = location.href,
  day: string = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' }).format(new Date()),
): ForumProbeResult {
  const empty = (state: ForumProbeResult['state']): ForumProbeResult => ({ state, dailyCredit: false, replyAvailable: false })
  let url: URL
  try { url = new URL(rawUrl) } catch { return empty('unsupported') }
  if (url.protocol !== 'https:' || !['www.sehuatang.org', 'www.sehuatang.net'].includes(url.hostname) || url.port || url.username || url.password) return empty('unsupported')
  const txt = (el: Element | null) => (el?.textContent ?? '').replace(/\s+/g, ' ').trim()
  if (/just a moment|attention required/i.test(doc.title) || doc.querySelector('#challenge-form,.cf-turnstile,iframe[src*="challenges.cloudflare.com"],input[name="seccodeverify"],input[name="password"]')) return empty('needs_attention')
  const isCredit = url.pathname === '/home.php' && url.searchParams.get('mod') === 'spacecp' && url.searchParams.get('ac') === 'credit' && url.searchParams.get('showcredit') === '1'
  const header = doc.querySelector('#um, #hd .um')
  const headerText = txt(header)
  const headerKnown = Boolean(header?.querySelector('a[href*="uid="],a[href*="space-uid-"]') && /积分\s*[:：]\s*\d+/.test(headerText) && /用户组\s*[:：]\s*\S+/.test(headerText))
  const balances = isCredit ? txt(doc.querySelector('#ct .creditl')) : ''
  const balanceKnown = /金钱\s*[:：]\s*-?\d+/.test(balances) && /积分\s*[:：]\s*-?\d+/.test(balances)
  if (!headerKnown && !balanceKnown && !doc.querySelector('#um a[href*="action=logout"], #hd .um a[href*="action=logout"]')) return empty('unknown')
  const dailyCredit = isCredit && Array.from(doc.querySelectorAll('tr')).some(row => {
    const cells = Array.from(row.children).filter(el => el.tagName === 'TD').map(txt)
    return cells.length === 4 && cells[0] === '积分规则' && /^金钱\s*\+\s*1$/.test(cells[1]) && cells[3].startsWith(`${day} `) && /^\d{4}-\d{2}-\d{2} (?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d)?$/.test(cells[3])
  })
  const isThread = (url.pathname === '/forum.php' && url.searchParams.get('mod') === 'viewthread' && /^\d+$/.test(url.searchParams.get('tid') ?? '')) || /^\/thread-\d+-\d+-\d+\.html$/.test(url.pathname)
  const replyAvailable = Boolean(isThread && doc.querySelector('#fastpostform input[name="formhash"]') && doc.querySelector('#fastpostform textarea[name="message"]:not([disabled])') && doc.querySelector('#fastpostform #fastpostsubmit:not([disabled])'))
  return { state: 'authenticated', dailyCredit, replyAvailable }
}
