// The app's own script in a document's page. The whole text can be typed in,
// as in any editor. The script compares what the page says with the version it
// was typed into, and tells the app only what differs.
//
// Somebody else may change the document meanwhile. While something typed isn't
// saved, a new version waits: the typing is saved first, and the service finds
// a clash. Only what can't be told apart that way is put together here, and
// then both texts stay.

import Foundation
import LinkRecords

/// What the page of a document says when something was typed.
struct DocumentSaid: Decodable, Equatable {
    /// The version it was typed into.
    let version: Int
    /// Whether it was typed while the last save was on its way, so that its
    /// version is the one of that save.
    let follows: Bool
    /// All that isn't saved yet.
    let typed: [DocumentTyped]
    /// What the page calls each new part until it has its id.
    let names: [String]
    /// Whether to save it now. While the owner still types it is only kept,
    /// so that it can be saved when the page is closed.
    let done: Bool

    init?(_ text: String) {
        guard let said = try? JSONDecoder().decode(Self.self, from: Data(text.utf8)) else {
            return nil
        }
        self = said
    }
}

/// A number of a sheet that was pressed in a document.
struct PressedNumber: Decodable {
    /// The id of what it follows there.
    let number: String
}

/// The card under a pressed number: where it comes from.
struct NumberSource: Encodable, Equatable {
    /// The number, so that a card that comes late isn't put under another one.
    let number: String
    /// Its name and its tab, or why that can't be said.
    let title: String
    /// What follows from it.
    var line: String?
    /// The button that opens its tab, and the tab.
    var open: String?
    var tab: String?
}

/// What the page is told once its typing is saved.
struct DocumentSaved: Encodable, Equatable {
    /// The version that holds it.
    let version: Int
    /// The ids of the new parts, in the order they were told of.
    let added: [String]
    /// Whether that version holds something the page doesn't show.
    let holdsMore: Bool
}

/// Why the typing of a page isn't saved.
struct DocumentRefused: Encodable, Equatable {
    /// What to say about it on the page.
    let text: String
    /// Whether somebody else changed what was typed in.
    let changed: Bool
}

/// A version of the document, for the page to show.
struct DocumentFill: Encodable, Equatable {
    /// Which version.
    let version: Int
    /// What the page says in it.
    let text: String
    /// What to say when both changed the same words.
    let clash: String
}

/// The script, by the name its functions are called by.
enum DocumentScript {
    static let name = "document"

    /// The script. It acts only on real presses and keys, and reads the page
    /// piece by piece into texts, marks and ids.
    static let source = #"""
        const MARKS = { B: 'bold', STRONG: 'bold', I: 'italic', EM: 'italic', S: 'strike',
            STRIKE: 'strike', DEL: 'strike', CODE: 'code' }
        const TEXTS = /^(P|H[1-6]|BLOCKQUOTE|PRE|DIV)$/
        const LISTS = /^(UL|OL)$/
        const LONGEST_WAIT = 20000
        const main = () => document.querySelector('main')

        // The words of an element as runs. A list under an item is not its text.
        const runsOf = nodes => {
            const runs = []
            const add = (text, marks) => {
                const last = runs[runs.length - 1]
                if (!text) return
                if (last && JSON.stringify({ ...last, text: '' }) ===
                    JSON.stringify({ text: '', ...marks })) last.text += text
                else runs.push({ text, ...marks })
            }
            const read = (node, marks) => {
                if (node.nodeType === Node.TEXT_NODE) return add(node.data, marks)
                if (node.nodeType !== Node.ELEMENT_NODE) return
                if (node.tagName === 'BR') return add('\n', marks)
                if (node.dataset.number) {
                    const inside = {}
                    for (const each of node.querySelectorAll('*'))
                        if (MARKS[each.tagName]) inside[MARKS[each.tagName]] = true
                        else if (each.tagName === 'A') inside.link = each.getAttribute('href')
                    runs.push({ text: node.textContent, ...marks, ...inside,
                        number: node.dataset.number })
                    return
                }
                if (node.tagName === 'BUTTON' || LISTS.test(node.tagName)) return
                if (TEXTS.test(node.tagName) && runs.length) add('\n', {})
                const mark = MARKS[node.tagName]
                const more = node.tagName === 'A' ? { link: node.getAttribute('href') }
                    : mark && !(mark === 'code' && node.parentElement.tagName === 'PRE')
                        ? { [mark]: true } : {}
                const all = { ...marks, ...more }
                for (const child of node.childNodes) read(child, all)
            }
            for (const node of nodes) read(node, {})
            // An empty line is kept open by a line end that nobody typed.
            while (runs.length && !runs[runs.length - 1].code) {
                const last = runs[runs.length - 1]
                if (last.number) break
                last.text = last.text.replace(/\s+$/, '')
                if (last.text) break
                runs.pop()
            }
            return runs
        }

        // Everything the page says, in order: texts, tables, and what can
        // only be deleted, such as a chart.
        const blocks = root => {
            const found = []
            const text = (element, nodes, named, kind) => found.push({
                element, named, runs: runsOf(nodes), kind: kind === 'DIV' ? 'P' : kind,
                part: named?.dataset.part ?? element?.dataset.item ?? null,
                done: named?.closest('li')?.querySelector(':scope > .tick')
                    ?.getAttribute('aria-checked') ?? null })
            const read = parent => {
                let loose = []
                const flush = () => {
                    if (loose.some(node => node.textContent.trim())) text(null, loose, null, 'P')
                    loose = []
                }
                for (const node of parent.childNodes) {
                    const tag = node.tagName
                    const table = tag === 'TABLE' ? node : tag && node.querySelector?.('table')
                    const isBlock = tag && (table || TEXTS.test(tag) || LISTS.test(tag)
                        || tag === 'LI' || tag === 'FIGURE' || tag === 'HR')
                    if (!isBlock) { loose.push(node); continue }
                    flush()
                    if (table) {
                        const cells = [...table.querySelectorAll('[data-cell]')]
                        found.push({ element: table, named: table, kind: 'TABLE',
                            part: table.dataset.part ?? null, cells: new Map(cells.map(
                                cell => [cell.dataset.cell, runsOf(cell.childNodes)])) })
                    } else if (tag === 'FIGURE' || tag === 'HR') {
                        found.push({ element: node, named: node, kind: tag,
                            part: node.dataset.part ?? null })
                    } else if (LISTS.test(tag)) {
                        read(node)
                    } else if (tag === 'LI') {
                        const own = [...node.childNodes].filter(each => !LISTS.test(each.tagName))
                        text(node, own, node.querySelector(':scope > [data-part]'), 'LI')
                        for (const under of node.children) if (LISTS.test(under.tagName)) read(under)
                    } else if (tag === 'DIV' && [...node.children].some(
                        each => TEXTS.test(each.tagName) || LISTS.test(each.tagName))) {
                        read(node)
                    } else {
                        text(node, node.childNodes, node.dataset.part ? node : null, tag)
                    }
                }
                flush()
            }
            read(root)
            return found
        }
        const isEmpty = block => block.runs !== undefined && !block.runs.length
        // A chart and a diagram say what is drawn in them.
        const said = block => block.kind === 'FIGURE' ? block.element.innerHTML
            : block.runs === undefined
                ? JSON.stringify([...block.cells ?? []]) : JSON.stringify([block.runs, block.done])

        // The version typed in, and what the page said in it: its parts by id.
        let base = { version: 0, parts: new Map() }
        // The save under way, a version that waits for the typing to be saved,
        // and whether `base.version` holds more than the page shows.
        let sending = null, next = null, waits = false
        let note = null, named = 0

        // Splitting a paragraph gives both halves its id. The one that still
        // says the same keeps it, or else the first that says anything.
        const owned = list => {
            const owners = new Map()
            for (const block of list) {
                const was = base.parts.get(block.part), old = owners.get(block.part)
                if (!was) continue
                const same = said(block) === was.said && said(old ?? block) !== was.said
                if (!old || same || (isEmpty(old) && !isEmpty(block))) owners.set(block.part, block)
            }
            return owners
        }
        const entry = block => ({ said: said(block), runs: block.runs, cells: block.cells,
            done: block.done })
        const partsOf = list => new Map(list.map(each => [each.part, entry(each)]))
        const wasEmpty = part => base.parts.get(part).runs?.length === 0

        // What was typed since `base`, and the blocks that are new.
        const differs = () => {
            const list = blocks(main()), owners = owned(list), typed = [], fresh = []
            const stay = new Map()
            let before = null, item = null
            for (const block of list) {
                const { part } = block
                if (owners.get(part) === block) {
                    before = part
                    if (block.kind !== 'LI') item = null
                    // An empty part is a deleted one, unless it was empty before.
                    if (isEmpty(block) && !wasEmpty(part)) continue
                    if (block.kind === 'LI') item = part
                    stay.set(part, block)
                    typed.push(...changed(block, base.parts.get(part)))
                } else if (block.runs && !isEmpty(block)) {
                    const like = block.kind === 'LI' && !base.parts.has(part) ? item : part
                    typed.push({ kind: 'add', runs: block.runs, ...(before && { part: before }),
                        ...(base.parts.has(like) && { like }) })
                    fresh.push(block)
                }
            }
            for (const part of base.parts.keys())
                if (!stay.has(part)) typed.push({ kind: 'remove', part })
            return { typed, fresh, stay, list, owners }
        }
        const changed = (block, old) => {
            const { part, runs, cells, done } = block, typed = []
            if (cells) {
                for (const [cell, was] of old.cells) {
                    const now = cells.get(cell) ?? []
                    if (JSON.stringify(now) === JSON.stringify(was)) continue
                    const [row, column] = cell.split('.').map(Number)
                    typed.push({ kind: 'write', part, runs: now, row, column })
                }
            } else if (runs) {
                if (JSON.stringify(runs) !== JSON.stringify(old.runs))
                    typed.push({ kind: 'write', part, runs })
                if (done !== null && done !== old.done)
                    typed.push({ kind: 'tick', part, done: done === 'true' })
            }
            return typed
        }

        let draft = null, late = null
        const tell = done => {
            clearTimeout(draft)
            draft = null
            wrapLoose()
            const { typed, fresh, stay } = differs()
            // One save at a time: the next is told of once this one is back.
            if (!done || sending || waits || !typed.length)
                return say(JSON.stringify({ version: base.version, follows: Boolean(sending),
                    typed, names: [], done: false }))
            clearTimeout(late)
            late = null
            // The new parts have a name of the page's own until they are saved,
            // so typing in them goes on like in any other.
            const names = fresh.map(() => `new:${++named}`)
            sending = { base, names }
            holdCaret(() => fresh.forEach((block, at) => name(block, names[at])))
            const parts = new Map([...stay].map(([part, block]) => [part, entry(block)]))
            fresh.forEach((block, at) => parts.set(names[at], entry(block)))
            base = { version: base.version, parts }
            say(JSON.stringify({ version: base.version, follows: false, typed, names, done: true }))
        }
        const later = () => {
            // Not put off by the next key, so what is kept is never old.
            draft ??= setTimeout(() => tell(false), 200)
            late ??= setTimeout(() => { late = null; tell(true) }, LONGEST_WAIT)
        }
        const touched = () => { clearNote(); later() }
        const clearNote = () => { note?.remove(); note = null }
        const showNote = text => {
            clearNote()
            note = document.createElement('aside')
            note.setAttribute('role', 'status')
            note.textContent = text
            document.body.append(note)
        }

        // Words that stand in no paragraph get one, so they can have an id.
        const wrapLoose = () => {
            const loose = [...main().childNodes].filter(node => node.nodeType === Node.TEXT_NODE
                ? node.data.trim() : /^(B|STRONG|I|EM|S|STRIKE|DEL|CODE|A|SPAN|BR)$/.test(node.tagName))
            if (!loose.length) return
            holdCaret(() => {
                let last = null
                for (const node of loose) {
                    const before = node.previousSibling
                    if (!last || before !== last) {
                        last = document.createElement('p')
                        node.before(last)
                    }
                    last.append(node)
                }
            })
        }
        // Whether the keyboard is in another part of the app, such as the chat. The
        // document has the page's focus then too, and a caret put in it would take
        // the keyboard back: what one types in the chat would go in the document.
        let isAway = false
        // Where one was, once words moved meanwhile and took the caret out of them.
        let left = null
        const isIn = () => document.activeElement === main()
        const comeBack = () => {
            isAway = false
            if (left && [main(), document.body].includes(document.activeElement)) select(left)
            left = null
        }
        addEventListener('focus', event => { if (event.target === window) comeBack() })
        for (const kind of ['mousedown', 'keydown'])
            addEventListener(kind, event => { if (event.isTrusted) comeBack() }, true)

        const selected = () => {
            const { anchorNode, anchorOffset, focusNode, focusOffset } = getSelection()
            return { anchorNode, anchorOffset, focusNode, focusOffset, at: caret() }
        }
        const select = ({ anchorNode, anchorOffset, focusNode, focusOffset, at }) => {
            main().focus({ preventScroll: true })
            if (!anchorNode?.isConnected || !focusNode?.isConnected) return putCaret(at)
            // What holds the place may hold less by now.
            const within = (node, offset) => Math.min(offset, node.length ?? node.childNodes.length)
            getSelection().setBaseAndExtent(anchorNode, within(anchorNode, anchorOffset),
                focusNode, within(focusNode, focusOffset))
        }
        // Moving words about takes the caret out of them.
        const holdCaret = work => {
            const before = left ?? (isIn() ? selected() : null)
            work()
            if (!before) return
            if (!isAway) return select(before)
            const now = getSelection()
            if (now.focusNode !== before.focusNode || now.focusOffset !== before.focusOffset) left = before
        }

        // Where the caret is, by its part and the letters before it.
        const caret = () => {
            const chosen = getSelection()
            const node = chosen.rangeCount ? chosen.focusNode : null
            const from = node && (node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement)
            if (!from || !isIn() || !main().contains(from)) return null
            const place = from.closest('[data-cell]') ?? from.closest('[data-part]')
            const part = from.closest('[data-part]')?.dataset.part
            if (!part) return null
            const range = document.createRange()
            range.setStart(place, 0)
            range.setEnd(node, chosen.focusOffset)
            return { part, cell: place.dataset.cell, letters: range.toString().length }
        }
        const putCaret = at => {
            let place = at && find(at.part)
            if (place && at.cell) place = place.querySelector(`[data-cell="${CSS.escape(at.cell)}"]`)
            if (!place) return
            const walk = document.createTreeWalker(place, NodeFilter.SHOW_TEXT)
            let left = at.letters, node = walk.nextNode()
            while (node && left > node.length) {
                const next = walk.nextNode()
                if (!next) { left = node.length; break }
                left -= node.length
                node = next
            }
            getSelection().collapse(node ?? place, node ? left : 0)
        }
        const find = part => main().querySelector(`[data-part="${CSS.escape(part)}"]`)

        const insert = text => {
            const node = getSelection().focusNode
            const lines = (node?.parentElement?.closest('pre') ? /\n/ : /\n+/)
            text.replace(/\r\n?/g, '\n').split(lines).forEach((line, at) => {
                if (at) splitOrBreak()
                if (line) document.execCommand('insertText', false, line)
            })
        }
        const splitOrBreak = () => {
            const node = getSelection().focusNode
            const from = node?.nodeType === Node.ELEMENT_NODE ? node : node?.parentElement
            const oneText = from?.closest('td,th,blockquote,pre,.note')
            document.execCommand(oneText ? 'insertLineBreak' : 'insertParagraph')
        }

        const inHeading = () => {
            const node = getSelection().focusNode
            const from = node?.nodeType === Node.ELEMENT_NODE ? node : node?.parentElement
            return Boolean(from?.closest('h1,h2,h3,h4'))
        }
        // `beforeinput` for what the page's own editing would do another way.
        const typing = event => {
            if (event.inputType === 'insertParagraph') {
                const node = getSelection().focusNode
                const from = node?.nodeType === Node.ELEMENT_NODE ? node : node?.parentElement
                if (!event.isTrusted || !from?.closest('td,th,blockquote,pre,.note')) return
                event.preventDefault()
                document.execCommand('insertLineBreak')
            } else if (event.inputType === 'insertLineBreak' && inHeading()) {
                // A heading is one line.
                event.preventDefault()
            } else if (/^insertFrom(Paste|Drop|Yank)/.test(event.inputType)) {
                // Only words come in, so the document keeps one look.
                event.preventDefault()
                const text = event.dataTransfer?.getData('text/plain') ?? event.data
                if (text) insert(text)
            } else if (/^format/.test(event.inputType)
                && !/^format(Bold|Italic|StrikeThrough)$/.test(event.inputType)) {
                event.preventDefault()
            }
        }
        const tick = button => {
            button.setAttribute('aria-checked', String(button.getAttribute('aria-checked') !== 'true'))
            tell(true)
        }
        // The card under a number that follows a sheet, and the number. It stands
        // outside the document, whose words are saved.
        let card = null, pressed = null
        const closeCard = () => {
            if (card?.contains(document.activeElement)) pressed?.focus()
            card?.remove()
            card = pressed = null
        }
        const pressNumber = number => {
            closeCard()
            pressed = number
            say(JSON.stringify({ number: number.dataset.number }))
        }
        addEventListener('click', event => {
            if (!event.isTrusted || card?.contains(event.target)) return
            const number = event.target.closest?.('[data-number]')
            const again = number && number === pressed
            closeCard()
            if (number && !again) pressNumber(number)
        })

        const begin = () => {
            const root = main()
            root.contentEditable = 'true'
            document.execCommand('defaultParagraphSeparator', false, 'p')
            document.execCommand('styleWithCSS', false, false)
            base = { version: Number(root.dataset.version), parts: partsOf(blocks(root)) }
            root.addEventListener('beforeinput', typing)
            root.addEventListener('input', touched)
            root.addEventListener('blur', () => {
                // Only when the whole page lost the keyboard has it the focus still.
                if (isIn()) isAway = true
                tell(true)
            })
        }
        addEventListener('DOMContentLoaded', begin)
        addEventListener('mousedown', event => {
            const button = event.target.closest?.('.tick')
            if (!event.isTrusted || event.button || !button) return
            event.preventDefault()
            tick(button)
        })
        addEventListener('keydown', event => {
            if (!event.isTrusted || event.isComposing) return
            const button = event.target.closest?.('.tick')
            if (button && (event.key === ' ' || event.key === 'Enter')) {
                event.preventDefault()
                return tick(button)
            }
            if (event.key === 'Escape') closeCard()
            const number = event.target.closest?.('[data-number]')
            if (number && (event.key === ' ' || event.key === 'Enter')) {
                event.preventDefault()
                return pressNumber(number)
            }
            const mark = { b: 'bold', i: 'italic' }[event.key.toLowerCase()]
            if (event.metaKey && !event.shiftKey && !event.altKey && !event.ctrlKey && mark) {
                event.preventDefault()
                document.execCommand(mark)
            }
        })

        return {
            keyboardLeft: () => {
                isAway = true
                if (main()?.isContentEditable) tell(true)
            },
            // Where the pressed number comes from.
            source: text => {
                const given = JSON.parse(text)
                if (pressed?.dataset.number !== given.number || !pressed.isConnected) return
                card?.remove()
                card = document.createElement('div')
                card.className = 'card'
                card.setAttribute('role', 'dialog')
                const put = (tag, words) => {
                    const element = document.createElement(tag)
                    element.textContent = words
                    card.append(element)
                    return element
                }
                put('h2', given.title)
                if (given.line) put('p', given.line)
                if (given.open) put('button', given.open).addEventListener('click', event => {
                    if (!event.isTrusted) return
                    closeCard()
                    say(JSON.stringify({ tab: given.tab }))
                })
                document.body.append(card)
                const at = pressed.getBoundingClientRect()
                const right = document.documentElement.clientWidth - card.offsetWidth - 12
                card.style.left = `${Math.max(12, Math.min(at.left, right)) + scrollX}px`
                card.style.top = `${at.bottom + 8 + scrollY}px`
                card.scrollIntoView({ block: 'nearest' })
            },
            // A version of the document.
            fill: text => {
                const given = JSON.parse(text)
                if (given.version < (next?.version ?? base.version)) return
                next = given
                settle()
            },
            // The typing that was told of is in this version.
            saved: text => {
                if (!sending) return
                const { version, added, holdsMore } = JSON.parse(text)
                sending.names.forEach((from, at) => rename(from, added[at]))
                base.version = version
                waits = holdsMore
                sending = null
                if (note?.dataset.why) clearNote()
                settle()
            },
            // Why it wasn't saved. It stays on the page.
            refused: text => {
                if (!sending) return
                const { text: why, changed: byOthers } = JSON.parse(text)
                base = sending.base
                waits = byOthers
                sending = null
                showNote(why)
                note.dataset.why = 'refused'
                settle()
            },
        }

        // Shows the version that waits, once no typing is lost by it.
        function settle() {
            if (!next || sending) return
            if (next.version < base.version) { next = null; return }
            const isTyped = differs().typed.length > 0
            if (isTyped && !waits && next.version > base.version) return tell(true)
            const given = next, page = main().cloneNode(false)
            next = null
            page.innerHTML = given.text
            const there = blocks(page)
            if (!isTyped) replace(page, there)
            else if (waits) holdCaret(() => putTogether(page, there, given.clash))
            else takeAsSaved(there)
            base = { version: given.version, parts: there.parts ?? partsOf(there) }
            waits = false
            if (isTyped) isIn() && !isAway ? later() : tell(true)
        }

        function replace(page, there) {
            const here = blocks(main()).filter(each => !isEmpty(each))
            const full = there.filter(each => !isEmpty(each))
            // The same words: the caret and what can be undone stay.
            if (here.length === full.length && here.every((each, at) => each.kind === full[at].kind
                && each.part === full[at].part && said(each) === said(full[at]))) return
            holdCaret(() => main().replaceChildren(...page.childNodes))
        }

        // The page has what was typed since. All else is as the service keeps
        // it, which may write a text in another way than the page did.
        function takeAsSaved(there) {
            const byPart = new Map(there.map(each => [each.part, each]))
            for (const [part, block] of owned(blocks(main()))) {
                const now = byPart.get(part)
                if (now?.runs && block.named && now.named && said(now) !== said(block)
                    && said(block) === base.parts.get(part).said)
                    block.named.replaceChildren(...now.named.childNodes)
            }
        }

        // Puts what was typed into a version that holds changes by others.
        // Where both wrote the same words, the typed ones stand right after.
        function putTogether(page, there, clash) {
            there.parts = partsOf(there)
            const { list, owners, stay } = differs()
            const byPart = new Map(there.map(each => [each.part, each]))
            let last = null, clashes = false
            // Puts words after the block before them, in a paragraph or an item.
            const put = (nodes, isItem) => {
                const made = document.createElement(isItem && last?.tagName === 'LI' ? 'li' : 'p')
                made.append(...nodes)
                if (made.tagName === 'P') while (last && last.parentElement !== page) last = last.parentElement
                last ? last.after(made) : page.prepend(made)
                last = made
            }
            const wordsOf = block => [...(block.named ?? block.element).childNodes].filter(
                each => !LISTS.test(each.tagName) && each.tagName !== 'BUTTON')
            for (const block of list) {
                const { part } = block, was = base.parts.get(part), now = byPart.get(part)
                if (owners.get(part) !== block) {
                    if (block.runs && !isEmpty(block)) put(wordsOf(block), block.kind === 'LI')
                    continue
                }
                if (now) last = now.element
                if (!stay.has(part)) continue
                for (const typed of changed(block, was)) {
                    const cell = typed.row === undefined ? null : `${typed.row}.${typed.column}`
                    const same = now && (cell === null
                        ? JSON.stringify(now.runs) === JSON.stringify(was.runs)
                        : JSON.stringify([...now.cells.keys()]) === JSON.stringify([...was.cells.keys()])
                            && JSON.stringify(now.cells.get(cell)) === JSON.stringify(was.cells.get(cell)))
                    if (typed.kind === 'tick') {
                        now?.named?.closest('li')?.querySelector(':scope > .tick')
                            ?.setAttribute('aria-checked', String(typed.done))
                        continue
                    }
                    const find = block => cell === null ? block.named
                        : block.element.querySelector(`[data-cell="${cell}"]`)
                    const nodes = [...find(block).childNodes]
                    if (same) find(now).replaceChildren(...nodes)
                    else if (typed.runs.length) { clashes = true; put(nodes, block.kind === 'LI') }
                }
            }
            for (const [part, was] of base.parts) {
                const now = byPart.get(part)
                if (stay.has(part) || !now || said(now) !== was.said) continue
                // An item is only emptied, since others may stand under it.
                if (now.kind === 'LI') now.named.replaceChildren()
                else now.element.remove()
            }
            main().replaceChildren(...page.childNodes)
            clearNote()
            if (clashes) showNote(clash)
        }

        function rename(from, to) {
            for (const each of main().querySelectorAll(`[data-part="${from}"],[data-item="${from}"]`))
                for (const key of ['part', 'item']) if (each.dataset[key] === from) each.dataset[key] = to
            base.parts = new Map([...base.parts].map(([part, was]) => [part === from ? to : part, was]))
        }

        // Gives a text its part's id, on the element that carries it.
        function name(block, part) {
            const { element, named } = block
            if (element.tagName === 'LI') element.dataset.item = part
            if (named) named.dataset.part = part
            else if (element.tagName === 'LI') {
                const span = document.createElement('span')
                span.append(...[...element.childNodes].filter(each =>
                    !LISTS.test(each.tagName) && each.tagName !== 'BUTTON'))
                span.dataset.part = part
                const box = element.querySelector(':scope > .tick')
                if (box) box.after(span)
                else element.prepend(span)
            } else element.dataset.part = part
        }
        """#
}
