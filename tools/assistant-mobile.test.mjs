// Build client/dist first. Run with Playwright available to Node (e.g. via NODE_PATH).
import assert from "node:assert/strict"
import { readFile } from "node:fs/promises"
import { createServer } from "node:http"
import { createRequire } from "node:module"
import { extname } from "node:path"

const require = createRequire(import.meta.url)
const { webkit } = require("playwright-core")
const dist = new URL("../client/dist/", import.meta.url)
const banner = '<aside id="test-banner" style="height:32px;background:#fde68a;text-align:center">TEST</aside>'
const index = (await readFile(new URL("index.html", dist), "utf8")).replace('<div id="root">', banner + '<div id="root">')
const mime = { ".js": "text/javascript", ".css": "text/css", ".png": "image/png", ".woff2": "font/woff2" }
const server = createServer(async (request, response) => {
  const path = new URL(request.url, "http://127.0.0.1").pathname
  if (path === "/owner") return response.writeHead(200, { "Content-Type": "text/html" }).end(index)
  if (!/^\/[a-zA-Z0-9_./-]+$/.test(path)) return response.writeHead(404).end()
  try {
    const body = await readFile(new URL("." + path, dist))
    return response.writeHead(200, { "Content-Type": mime[extname(path)] ?? "application/octet-stream" }).end(body)
  } catch {
    return response.writeHead(404).end()
  }
})
await new Promise((ready) => server.listen(0, "127.0.0.1", ready))
const url = "http://127.0.0.1:" + server.address().port + "/owner#assistant"
const as_of = new Date().toISOString()
const coverage = { as_of, coverage: ["Khalifa City"] }
const owner = { id: "test-owner", full_name: "Test Owner", email: "example@example.test",
  is_owner: true, profile_complete: true, roles: ["Owner"], permissions: ["dashboard.view"], branches: [] }
const report = { ...coverage, answer: "There are no orders today.", charts: [], fact_proposals: [],
  checked_data: true, data_source: "test", blocks: [
    { type: "kpi_grid", items: [
      { label: "Sales", value: "AED 0.00", detail: "0 orders" },
      { label: "Money received", value: "AED 1,234.50", detail: "2 payments" },
      { label: "Late", value: "0", detail: "0 orders" },
    ] },
    { type: "text", text: "Sample report. ".repeat(180) },
  ] }

async function mobileFlow(browser, width) {
  const page = await browser.newPage({ viewport: { width, height: 844 }, isMobile: true, hasTouch: true })
  page.setDefaultTimeout(8000)
  const chats = new Map()
  const errors = []
  page.on("pageerror", (error) => errors.push(error.message))
  await page.route("https://fonts.googleapis.com/**", (route) => route.fulfill({ contentType: "text/css", body: "" }))
  await page.route("**/api/**", (route) => {
    const path = new URL(route.request().url()).pathname
    let data = null
    if (path.endsWith("/auth/me/")) data = owner
    if (path.endsWith("/welcome/")) data = { ...coverage, greeting: "Good morning, Boss.", small_talk: "Ready for today?", suggestions: [] }
    if (path.endsWith("/chat/")) {
      const { question, conversation_id } = route.request().postDataJSON()
      const id = conversation_id ?? String(chats.size + 1)
      const chat = chats.get(id) ?? { id, title: question, updated_at: as_of, turns: [] }
      chat.turns.push({ question, sent: as_of, result: report })
      chats.set(id, chat)
      data = { ...report, conversation_id: id }
    }
    if (path.endsWith("/conversations/")) {
      data = { items: [...chats.values()].reverse().map(({ id, title, updated_at }) => ({ id, title, updated_at })), total_pages: 1 }
    }
    const id = path.match(/\/conversations\/(\d+)\/$/)?.[1]
    if (id) data = chats.get(id)
    return route.fulfill({ json: { success: true, data } })
  })

  const welcome = page.getByRole("heading", { name: "What shall we look at, Boss?" })
  const header = page.locator(".assistant-chat-header")
  const nav = page.getByRole("navigation", { name: "Main menu" })
  const composer = page.locator(".assistant-form")
  const input = page.getByRole("textbox", { name: "Message to Comfort Assistant" })
  const history = page.getByRole("button", { name: "History", exact: true })
  const thread = page.getByRole("log", { name: "Conversation" })

  async function send(question) {
    await input.fill(question)
    await page.getByRole("button", { name: "Send message" }).click()
    await page.locator(".assistant-kpis").waitFor()
  }

  await page.goto(url)
  try {
    await welcome.waitFor()
  } catch (error) {
    throw new Error(`Could not load Assistant at ${page.url()}: ${await page.locator("body").innerText()}. ${errors.join("; ")}`, { cause: error })
  }
  await send("How are sales today?")
  assert.equal(await header.getByRole("heading").innerText(), "Comfort Assistant")
  assert.match(await header.innerText(), /Online\s+· Khalifa City/)
  const originalHeader = await header.boundingBox()
  const bannerBox = await page.locator("#test-banner").boundingBox()
  assert.ok(originalHeader.y >= bannerBox.y + bannerBox.height)
  assert.deepEqual(await nav.getByRole("link").allTextContents(), ["Home", "Sales", "Customers", "Money", "Assistant"])
  const navBox = await nav.boundingBox()
  const composerBox = await composer.boundingBox()
  assert.ok(composerBox.y + composerBox.height <= navBox.y)
  assert.ok(navBox.y + navBox.height <= 845)
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false)
  await page.locator(".assistant-kpis").evaluate((grid) => {
    const [first, second, third] = [...grid.children].map((tile) => tile.getBoundingClientRect())
    if (first.top !== second.top || third.top <= first.top || third.width <= first.width) {
      throw Error("Expected two KPI tiles and a third full-width tile")
    }
    for (const value of grid.querySelectorAll("dd > span")) {
      const detail = value.nextElementSibling
      if (value.scrollWidth > value.clientWidth || detail.getBoundingClientRect().top < value.getBoundingClientRect().bottom) {
        throw Error("Expected the value to fit on one line with its detail below")
      }
    }
  })
  await thread.evaluate((list) => {
    list.scrollTop = list.scrollHeight
    if (list.scrollTop === 0) throw Error("The long answer should scroll inside the conversation")
  })
  assert.equal((await header.boundingBox()).y, originalHeader.y)

  // WebKit's mobile context has no native keyboard. Emulate iOS changing only the visual viewport.
  await input.focus()
  await page.evaluate(() => {
    Object.defineProperty(visualViewport, "height", { configurable: true, value: 520 })
    visualViewport.dispatchEvent(new Event("resize"))
  })
  await nav.waitFor({ state: "hidden" })
  const keyboardComposer = await composer.boundingBox()
  assert.ok(keyboardComposer.y + keyboardComposer.height <= 521)
  await page.evaluate(() => {
    Reflect.deleteProperty(visualViewport, "height")
    visualViewport.dispatchEvent(new Event("resize"))
  })
  await nav.waitFor()

  await page.getByRole("button", { name: "Back", exact: true }).click()
  await welcome.waitFor()
  await page.getByRole("button", { name: "New chat", exact: true }).click()
  await welcome.waitFor()
  await send("What needs attention?")
  assert.equal(chats.size, 2)
  assert.equal(await thread.getByText("How are sales today?", { exact: true }).count(), 0)
  await nav.getByRole("link", { name: "Home" }).click()
  await page.waitForURL("**/owner#home")
  await page.reload()
  await nav.getByRole("link", { name: "Assistant" }).click()
  await welcome.waitFor()
  await history.click()
  const dialog = page.getByRole("dialog", { name: "Chat history" })
  await dialog.getByRole("button", { name: /How are sales today/ }).click()
  await thread.getByText("How are sales today?", { exact: true }).waitFor()
  await input.fill("Which branch?")
  await page.getByRole("button", { name: "Send message" }).click()
  await thread.getByText("Which branch?", { exact: true }).waitFor()
  await page.waitForFunction(() => document.querySelectorAll(".assistant-kpis").length === 2)
  assert.equal(chats.get("1").turns.length, 2)
  assert.deepEqual(errors, [])
  await page.close()
  console.log("WebKit", width + "x844", "passed the Assistant flow, navigation, and simulated keyboard layout")
}

let browser
try {
  browser = await webkit.launch()
  for (const width of [390, 320]) await mobileFlow(browser, width)
} finally {
  await browser?.close()
  server.close()
}
