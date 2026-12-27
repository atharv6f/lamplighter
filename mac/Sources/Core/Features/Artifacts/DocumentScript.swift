// The app's own script in a document's page. The whole text can be typed in,
// as in any editor. The script compares what the page says with what was last
// saved, and tells the app only what differs.

import Foundation
import LinkRecords

/// What the page of a document says when something was typed.
struct DocumentSaid: Decodable, Equatable {
    /// All that isn't saved yet.
    let typed: [DocumentTyped]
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
        const said = block => block.runs === undefined
            ? JSON.stringify([...block.cells ?? []]) : JSON.stringify([block.runs, block.done])

        // Splitting a paragraph gives both halves its id. The one that still
        // says the same keeps it, or else the first that says anything.
        const owned = (list, saved) => {
            const owners = new Map()
            for (const block of list) {
                const old = owners.get(block.part)
                if (block.part === null || !saved.has(block.part)) continue
                const same = said(block) === saved.get(block.part)?.said
                if (!old || same || (isEmpty(old) && !isEmpty(block))) owners.set(block.part, block)
            }
            return owners
        }

        // What the page said when it was last filled, or sent to be saved.
        let saved = new Map(), sent = null, note = null
        const kept = list => new Map([...owned(list, new Map(list.map(each => [each.part])))]
            .map(([part, block]) => [part,
                { said: said(block), cells: block.cells, done: block.done, runs: block.runs }]))

        const differs = () => {
            const list = blocks(main()), owners = owned(list, saved), typed = [], stay = new Set()
            let before = null, item = null
            for (const block of list) {
                const { part } = block
                const mine = owners.get(part) === block
                if (mine) {
                    before = part
                    item = block.kind === 'LI' ? part : null
                    // An empty part is a deleted one, unless it was empty before.
                    if (isEmpty(block) && JSON.parse(saved.get(part).said)[0]?.length) continue
                    stay.add(part)
                    typed.push(...changed(block, saved.get(part)))
                } else if (block.runs && !isEmpty(block) && !sent?.has(block.element)) {
                    const like = block.kind === 'LI' ? part ?? item
                        : saved.has(part) ? part : null
                    typed.push({ kind: 'add', runs: block.runs, ...(before && { part: before }),
                        ...(like && { like }) })
                }
            }
            for (const part of saved.keys()) if (!stay.has(part)) typed.push({ kind: 'remove', part })
            return typed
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
            // One save at a time: the next is told of once this one is back.
            const typed = differs()
            const now = done && !sent && typed.length > 0
            say(JSON.stringify({ typed, done: now }))
            if (!now) return
            clearTimeout(late)
            late = null
            const list = blocks(main())
            sent = new Set(list.filter(each => each.element).map(each => each.element))
            sent.before = saved
            saved = kept(list)
        }
        const touched = () => {
            clearNote()
            clearTimeout(draft)
            draft = setTimeout(() => tell(false), 400)
            late ??= setTimeout(() => { late = null; tell(true) }, LONGEST_WAIT)
        }
        const clearNote = () => { note?.remove(); note = null }

        // Where the caret is, by its part and the letters before it. A new
        // text has no id yet, and is found by its place.
        const caret = (here, there) => {
            const chosen = getSelection()
            const node = chosen.rangeCount ? chosen.focusNode : null
            const from = node && (node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement)
            if (!from || document.activeElement !== main() || !main().contains(from)) return null
            const at = here.findIndex(each => each.element?.contains(from)
                && !each.element.querySelector(':scope > :is(ul,ol)')?.contains(from))
            const place = from.closest('[data-cell]') ?? here[at]?.named ?? here[at]?.element
            const part = here[at]?.part
            const named = there.some(each => each.part === part) ? part : there[at]?.part
            if (!place || !named) return null
            const range = document.createRange()
            range.setStart(place, 0)
            range.setEnd(node, chosen.focusOffset)
            return { part: named, cell: place.dataset.cell, letters: range.toString().length }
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
            main().focus()
            getSelection().collapse(node ?? place, node ? left : 0)
        }
        const find = part => main().querySelector(`[data-part="${CSS.escape(part)}"]`)

        const insert = text => {
            text.replace(/\r\n?/g, '\n').split(/\n+/).forEach((line, at) => {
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

        // `beforeinput` for what the page's own editing would do another way.
        const typing = event => {
            if (event.inputType === 'insertParagraph') {
                const node = getSelection().focusNode
                const from = node?.nodeType === Node.ELEMENT_NODE ? node : node?.parentElement
                if (!event.isTrusted || !from?.closest('td,th,blockquote,pre,.note')) return
                event.preventDefault()
                document.execCommand('insertLineBreak')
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
        const begin = () => {
            const root = main()
            root.contentEditable = 'true'
            document.execCommand('defaultParagraphSeparator', false, 'p')
            document.execCommand('styleWithCSS', false, false)
            saved = kept(blocks(root))
            root.addEventListener('beforeinput', typing)
            root.addEventListener('input', touched)
            root.addEventListener('blur', () => tell(true))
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
            const mark = { b: 'bold', i: 'italic' }[event.key.toLowerCase()]
            if (event.metaKey && !event.shiftKey && !event.altKey && !event.ctrlKey && mark) {
                event.preventDefault()
                document.execCommand(mark)
            }
        })

        return {
            // The document as it is saved now. What is being typed goes on.
            fill: text => {
                const root = main(), next = root.cloneNode(false)
                next.innerHTML = text
                const full = each => !isEmpty(each)
                const here = blocks(root).filter(full), there = blocks(next).filter(full)
                const wasSent = sent
                sent = null
                const alike = here.length === there.length && here.every((each, at) =>
                    each.element && each.kind === there[at].kind && said(each) === said(there[at]))
                if (alike) {
                    // The same words: only new parts get their ids, and the
                    // caret and what can be undone stay.
                    here.forEach((each, at) => name(each, there[at].part))
                    saved = kept(there)
                    return
                }
                if (wasSent ? differs().length : document.activeElement === root && differs().length) {
                    keepTyping(here, there, wasSent)
                    return document.activeElement === root ? touched() : tell(true)
                }
                const at = caret(here, there)
                root.replaceChildren(...next.childNodes)
                saved = kept(blocks(root))
                putCaret(at)
            },
            // Why the typing wasn't saved. It stays on the page.
            refused: text => {
                if (sent) saved = sent.before
                sent = null
                clearNote()
                note = document.createElement('aside')
                note.setAttribute('role', 'status')
                note.textContent = text
                document.body.append(note)
            },
        }

        // Gives a text its part's id, on the element that carries it.
        function name(block, part) {
            const { element, named } = block
            if (element?.tagName === 'LI') element.dataset.item = part
            if (named) named.dataset.part = part
            else if (element?.tagName === 'LI') {
                const span = document.createElement('span')
                span.append(...[...element.childNodes].filter(each =>
                    !LISTS.test(each.tagName) && each.tagName !== 'BUTTON'))
                span.dataset.part = part
                const box = element.querySelector(':scope > .tick')
                if (box) box.after(span)
                else element.prepend(span)
            } else if (element) element.dataset.part = part
        }

        // Something was typed after the save, or while somebody else changed
        // the document. The new parts of the save get their ids, what others
        // wrote goes in where nothing was typed, and the rest waits.
        function keepTyping(here, there, wasSent) {
            const byPart = new Map(there.map(each => [each.part, each]))
            const owners = owned(here, saved)
            const taken = new Set(owners.keys())
            for (const block of here) {
                if (owners.get(block.part) === block || !wasSent?.has(block.element)) continue
                const match = there.find(each => !taken.has(each.part) && !saved.has(each.part)
                    && each.kind === block.kind)
                if (!match) continue
                taken.add(match.part)
                name(block, match.part)
                saved.set(match.part, kept([match]).get(match.part))
            }
            for (const [part, block] of owners) {
                const now = byPart.get(part)
                if (!now || said(block) !== saved.get(part).said) {
                    if (now) saved.set(part, kept([now]).get(part))
                    continue
                }
                if (said(now) === said(block) || !block.named || !now.named) continue
                block.named.innerHTML = now.named.innerHTML
                saved.set(part, kept([now]).get(part))
            }
        }
        """#
}
