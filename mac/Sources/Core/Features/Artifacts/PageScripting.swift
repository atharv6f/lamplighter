// The two scripts that stand between a page a model wrote and the app. One
// runs in the page's own world and gives it `lamplighter`, its way to its
// rows. What comes through it is the page's word and no more. The other runs
// in the app's world, where the page can't reach it, and tells a real press
// from one the page made up.

/// The scripts of a page a model wrote.
public enum PageScripting {
    /// What the page's script asks the app through.
    public static let door = "lamplighterPage"
    /// The event the page's script hears when rows have changed.
    static let changed = "lamplighterrows"
    /// The mark on an element that has rows behind it. The page can write it
    /// too, so what it holds is the page's word.
    static let behind = "data-behind"

    /// Gives the page `lamplighter`, and tells what goes wrong in the page.
    /// It runs before anything the page wrote.
    public static let forThePage = """
        (() => {
            const door = webkit.messageHandlers.\(door)
            const ask = async what => {
                try {
                    return JSON.parse(await door.postMessage(JSON.stringify(what)))
                } catch (error) {
                    const refused = new Error(error?.message ?? String(error))
                    refusals.add(refused)
                    throw refused
                }
            }
            const refusals = new WeakSet()
            const tell = (kind, line, error) => {
                door.postMessage(JSON.stringify({
                    what: 'broke', kind, line: line > 0 ? line : undefined,
                    error: typeof error === 'string' ? error.slice(0, 40) : undefined,
                })).catch(() => {})
            }
            const lamplighter = Object.freeze({
                // The owner's own day, as a sheet writes it. A script that asks
                // a date for its text gets the day in UTC.
                get today() {
                    const now = new Date()
                    const two = number => String(number).padStart(2, '0')
                    return [now.getFullYear(), two(now.getMonth() + 1), two(now.getDate())]
                        .join('-')
                },
                rows: async table => {
                    const tables = await ask({ what: 'rows' })
                    if (Object.hasOwn(tables, table)) return tables[table]
                    const there = Object.keys(tables).map(name => `"${name}"`).join(', ')
                    const refused = new Error(
                        `There is no table "${table}". The sheet has ${there}.`)
                    refusals.add(refused)
                    throw refused
                },
                save: async (table, row, cells) => {
                    await ask({
                        what: 'write', table: String(table), row: String(row),
                        cells: JSON.stringify(cells ?? {}),
                    })
                },
                add: (table, cells) => ask({
                    what: 'add', table: String(table), cells: JSON.stringify(cells ?? {}),
                }),
                remove: async (table, row) => {
                    await ask({ what: 'remove', table: String(table), row: String(row) })
                },
                behind: (element, table, rows) => {
                    const ids = [...rows].map(row => typeof row === 'string' ? row : row?.id)
                    element.setAttribute('\(behind)', JSON.stringify({
                        table: String(table), rows: ids.filter(id => typeof id === 'string'),
                    }))
                    element.setAttribute('role', 'button')
                    element.setAttribute('tabindex', '0')
                    element.style.cursor = 'pointer'
                },
                ask: async words => { await ask({ what: 'ask', text: String(words) }) },
                // True once it was done, and false when it wasn't.
                act: (place, form) => ask({
                    what: 'act', place: String(place), form: JSON.stringify(form ?? {}),
                }),
                onChange: run => { addEventListener('\(changed)', () => run()) },
            })
            Object.defineProperty(
                window, 'lamplighter', { value: lamplighter, configurable: true })
            addEventListener('error', event => {
                // The browser says this of a page that is merely slow to settle.
                if (String(event.message).startsWith('ResizeObserver loop')) return
                tell('stopped', event.lineno, event.error?.name)
            })
            addEventListener('unhandledrejection', event => {
                const reason = event.reason
                tell(
                    typeof reason === 'object' && reason && refusals.has(reason)
                        ? 'refused' : 'stopped',
                    reason?.line, reason?.name)
            })
            document.addEventListener('securitypolicyviolation', event => {
                tell('blocked', event.lineNumber)
            })
        })()
        """

    /// Tells the page that rows have changed.
    public static let tellChanged = "dispatchEvent(new Event('\(changed)'))"

    /// The name of the script in the app's own world.
    public static let watch = "watch"

    /// What that script says of a press or a key.
    public static let pressed = "pressed"
    /// What it says when the owner begins to press something as a button.
    public static let pressBegan = "press_began"

    /// Says `pressed` for each press and key of the owner's. A page can send
    /// events of its own, and `isTrusted` tells those apart. A `click` is left
    /// out, since a label the page presses passes a trusted one on. A press on
    /// something with rows behind it says what it holds and where it stands,
    /// and any other press, Escape or a scroll says `let_go`. `look`
    /// says what is wrong with what the page shows, and `height` how tall it is.
    public static let inTheAppsWorld = """
        const begins = event => event.type === 'pointerdown'
            || (event.type === 'keydown' && !event.repeat && (event.key === 'Enter'
                || (event.key === ' ' && event.target instanceof Element
                    && Element.prototype.matches.call(
                        event.target, 'button, summary, [role=button], input[type=button]'))))
        const tell = event => {
            if (event.isTrusted) say(begins(event) ? '\(pressBegan)' : '\(pressed)')
        }
        for (const kind of ['pointerdown', 'pointerup', 'mousedown', 'keydown'])
            addEventListener(kind, tell, { capture: true, passive: true })
        const own = 'button, input, select, textarea, a, summary, [contenteditable]'
        const pressedNumber = event => {
            if (!event.isTrusted) return
            const from = event.target
            const found = from instanceof Element
                ? Element.prototype.closest.call(from, '[\(behind)]') : null
            const byKey = event.type === 'keydown'
            if (!found || (byKey && found !== from)) return say('let_go')
            // A space would scroll the page, and a scroll closes the card.
            if (byKey && !Element.prototype.matches.call(found, own)) event.preventDefault()
            const box = Element.prototype.getBoundingClientRect.call(found)
            say(JSON.stringify({
                behind: Element.prototype.getAttribute.call(found, '\(behind)'),
                words: (found instanceof HTMLElement ? found.innerText : found.textContent)
                    .slice(0, 200),
                left: box.left, bottom: box.bottom,
            }))
        }
        addEventListener('click', pressedNumber, true)
        addEventListener('keydown', event => {
            if (event.key === 'Escape') say('let_go')
            else if (event.key === 'Enter' || event.key === ' ') pressedNumber(event)
        }, true)
        // The card stands where the number was.
        addEventListener('scroll', () => say('let_go'), true)
        const drawn = 'canvas, svg, img, input, button, select, textarea'
        const seen = element => {
            const box = element.getBoundingClientRect()
            return box.width > 0 && box.height > 0
        }
        const root = () => document.documentElement
        return {
            look: () => {
                const words = root().innerText
                const found = []
                if (!words.trim() && ![...document.querySelectorAll(drawn)].some(seen))
                    found.push({ kind: 'empty' })
                if (/(^|[\\s:(])(undefined|NaN|\\[object \\w+\\])($|[\\s.,;:)%])/.test(words))
                    found.push({ kind: 'no_value' })
                return JSON.stringify(found)
            },
            isWide: () => root().scrollWidth > innerWidth + 1 ? 'wide' : '',
            height: () => String(root().scrollHeight),
        }
        """
}
