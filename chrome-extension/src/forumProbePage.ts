import { inspectForumPage } from './forumProbe'
const tabs = document.querySelector<HTMLSelectElement>('#tabs')!
const result = document.querySelector<HTMLElement>('#result')!
const site = document.querySelector<HTMLSelectElement>('#site')!
const inspect = document.querySelector<HTMLButtonElement>('#inspect')!
const permitted = (raw: string) => {
  try { const url = new URL(raw); return url.protocol === 'https:' && ['www.sehuatang.org','www.sehuatang.net'].includes(url.hostname) && !url.port && !url.username && !url.password } catch { return false }
}
async function refresh() {
  const old = tabs.value
  tabs.replaceChildren()
  for (const tab of await chrome.tabs.query({})) {
    if (tab.id === undefined || !tab.url || !permitted(tab.url)) continue
    const option = document.createElement('option')
    option.value = String(tab.id)
    const url = new URL(tab.url)
    option.textContent = `${url.hostname}${url.pathname}（标签 ${tab.id}）`
    tabs.append(option)
  }
  if (Array.from(tabs.options).some(o => o.value === old)) tabs.value = old
  inspect.disabled = !tabs.value
}
document.querySelector('#openCredit')!.addEventListener('click', async () => {
  if (!['www.sehuatang.org','www.sehuatang.net'].includes(site.value)) return
  try { await chrome.tabs.create({ url: `https://${site.value}/home.php?mod=spacecp&ac=credit&showcredit=1`, active: true }) } catch { result.textContent = '无法打开网页，请检查浏览器。' }
})
document.querySelector('#refresh')!.addEventListener('click', () => void refresh().catch(() => { result.textContent = '无法列出浏览器标签页。' }))
inspect.addEventListener('click', async () => {
  inspect.disabled = true
  try {
    const tabId = Number(tabs.value)
    const tab = await chrome.tabs.get(tabId)
    if (!tab.url || !permitted(tab.url) || tab.status !== 'complete') { result.textContent = '页面尚未加载完成或不是允许的论坛页面。'; return }
    const [{ result: probe }] = await chrome.scripting.executeScript({ target: { tabId }, func: inspectForumPage })
    if (!probe) { result.textContent = '检测未取得页面证据。'; return }
    if (probe.state !== 'authenticated') { result.textContent = '登录未确认或遇到验证，请在浏览器中人工检查；已停止，不继续访问或提交。'; return }
    result.textContent = `登录：有效\n当日积分奖励：${probe.dailyCredit ? '检测到金钱 +1' : '未确认（请检查积分页）'}\n回复表单：${probe.replyAvailable ? '可用（尚未发表）' : '未确认（请打开一个主题页）'}`
  } catch { result.textContent = '读取失败，请检查页面连接或权限；未执行写入。' }
  finally { inspect.disabled = !tabs.value }
})
void refresh().catch(() => { result.textContent = '无法读取标签页，请重新打开诊断页面。' })
