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

    /// Says `pressed` for each press and key of the owner's. A page can send
    /// events of its own, and `isTrusted` tells those apart. A `click` is left
    /// out, since a label the page presses passes a trusted one on. `look`
    /// says what is wrong with what the page shows, and `height` how tall it is.
    public static let inTheAppsWorld = """
        const tell = event => { if (event.isTrusted) say('pressed') }
        for (const kind of ['pointerdown', 'pointerup', 'mousedown', 'keydown'])
            addEventListener(kind, tell, { capture: true, passive: true })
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
