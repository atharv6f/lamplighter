// The app's own script in a sheet's page, and what it and the app say to
// each other: a pressed number, a changed cell, and the card under a number.

import Foundation
import LinkRecords
import Words

/// What the owner did on a sheet's page.
public enum SheetSaid: Sendable, Equatable {
    /// Pressed a number, a total or a worked-out cell, by its id.
    case pressed(String)
    /// Wrote a cell: its row, its column's name, and what was typed.
    case wrote(row: String, column: String, text: String)
    /// Typed in the empty row at a table's end: the table, the column's name
    /// and what was typed.
    case added(table: String, column: String, text: String)
    /// Took a row out.
    case deleted(row: String)

    /// Reads what the script said. It gives nil for what no part of these
    /// tables could have said, since the page's words may be a model's.
    public init?(_ text: String, in tables: [ShownTable]) {
        guard let said = try? JSONDecoder().decode(Said.self, from: Data(text.utf8)) else {
            return nil
        }
        let ids = said.part.split(separator: ".", omittingEmptySubsequences: false)
            .map(String.init)
        if said.deletes == true {
            guard tables.contains(where: { $0.rows.contains { $0.id == said.part } }) else {
                return nil
            }
            self = .deleted(row: said.part)
            return
        }
        for table in tables {
            let column = table.columns.first { $0.id == ids.last }
            let row = table.rows.contains { $0.id == ids[0] }
            switch (ids.count, said.typed) {
            case (1, nil) where column?.total != nil || table.numbers.contains { $0.id == ids[0] }:
                self = .pressed(said.part)
                return
            case (2, nil) where row && column?.worked == true:
                self = .pressed(said.part)
                return
            case (2, let typed?):
                let isNew = ids[0] == table.id
                guard row || isNew, let column, !column.worked else { continue }
                // "20" typed under a percent is 20%, as in any sheet.
                let bare = column.type == "percent" && !typed.isEmpty && !typed.contains("%")
                let text = bare ? typed + "%" : typed
                self =
                    isNew
                    ? .added(table: table.id, column: column.name, text: text)
                    : .wrote(row: ids[0], column: column.name, text: text)
                return
            default: continue
            }
        }
        return nil
    }

    private struct Said: Decodable {
        let part: String
        let typed: String?
        let deletes: Bool?
    }
}

/// The script, and the texts its functions take.
public enum SheetScript {
    /// Its name, which its functions are called by.
    public static let name = "sheet"

    /// The change that writes one cell, as the type's own text for a row.
    public static func rowText(column: String, typed: String) -> String {
        encoded(.object([column: .string(typed)]))
    }

    /// The text that adds a row with one cell. `_new` has it added also when
    /// another row has the same key: the owner has typed one cell so far.
    public static func newRowText(column: String, typed: String) -> String {
        encoded(
            .object(["rows": .array([.object([column: .string(typed), "_new": .bool(true)])])]))
    }

    /// What `behind` takes: the card under a pressed number.
    public static func card(_ part: String, _ found: SheetBehindReturns) -> String {
        let many = found.parts.count > 1
        let parts = found.parts.map { each in
            let left = each.count - each.rows.count
            return Json.object([
                // One part is the number itself, which the card's title says.
                "words": many ? .string(each.words) : .null,
                "shown": .string(each.shown),
                "columns": .array(each.columns.map(Json.string)),
                "rows": .array(each.rows.map { .array($0.cells.map(Json.string)) }),
                "more": left > 0 ? .string(SheetWords.moreRows(left).text) : .null,
            ])
        }
        return encoded(
            .object([
                "part": .string(part),
                "title": .string("\(found.name), \(found.shown)"),
                "parts": .array(parts),
                "from": .array(found.cameFrom.map { .string(SheetWords.from($0).text) }),
            ]))
    }

    /// What `refused` takes: why a cell wasn't saved, or a number not worked out.
    public static func why(_ part: String, _ words: String) -> String {
        encoded(.object(["part": .string(part), "why": .string(words)]))
    }

    private static func encoded(_ value: Json) -> String {
        // A value made of texts always has a JSON text.
        let encoder = JSONEncoder()
        encoder.outputFormatting = .sortedKeys
        return (try? encoder.encode(value)).map { String(decoding: $0, as: UTF8.self) } ?? "{}"
    }

    /// The script. It acts only on real presses and keys, and puts every text
    /// in as text. It takes `click`, which a label in a page could pass on to
    /// another element: every tag in a sheet's page is the app's own, and none
    /// is a label.
    public static let source = #"""
        const DEAF_MS = 600
        let card = null, pressed = null, field = null
        // The keys typed while a cell is being saved. They are for the next cell.
        let ahead = []
        // Why something didn't work, while its card is there.
        let refusal = null
        // The cell that was being saved when the sheet was last drawn anew. That may
        // be another's change, and this cell may still be refused.
        let lately = null
        // Until when keys are let go. Whoever types without looking types on
        // after a cell was refused, and those keys were for the next one.
        let deafUntil = 0
        // A column's name and its total have the same id: the total is what one
        // can press.
        const parted = part => {
            const id = CSS.escape(part)
            return document.querySelector(`button[data-part="${id}"]`)
                ?? document.querySelector(`[data-part="${id}"], [data-new="${id}"]`)
        }
        // A cell of the empty row is no part yet, so nobody can write about it.
        const nameOf = cell => cell.dataset.part ?? cell.dataset.new
        const made = (tag, text = '', kind = '') => {
            const element = document.createElement(tag)
            element.textContent = text
            element.className = kind
            return element
        }
        const close = () => {
            card?.remove()
            pressed?.setAttribute('aria-expanded', 'false')
            card = pressed = refusal = null
        }
        // Under what it is about, and never past the page's right side.
        const place = (inside, about) => {
            card?.remove()
            card = made('div', '', 'card')
            card.setAttribute('role', 'dialog')
            card.append(...inside)
            const main = document.querySelector('main')
            main.append(card)
            const at = about.getBoundingClientRect(), all = main.getBoundingClientRect()
            const left = Math.min(at.left, all.right - card.offsetWidth) - all.left
            card.style.left = `${Math.max(0, left)}px`
            card.style.top = `${at.bottom - all.top + 8}px`
            // A total often stands at the window's edge, with no room under it.
            card.scrollIntoView({ block: 'nearest' })
        }
        const tableOf = (columns, rows) => {
            const table = made('table'), names = made('tr')
            names.append(...columns.map(name => made('th', name)))
            table.append(names)
            for (const cells of rows) {
                const row = made('tr')
                row.append(...cells.map(text => made('td', text)))
                table.append(row)
            }
            return table
        }

        const stop = () => {
            if (!field) return
            const { cell, before } = field
            field = null
            // The owner who went elsewhere stays there.
            const isIn = cell.contains(document.activeElement)
            cell.replaceChildren(...before)
            if (isIn) cell.focus()
        }
        const save = () => {
            if (!field || field.sent) return
            // Half a day has no value, and must not empty the cell.
            const { input, first, asDay } = field
            if (input.value === first || input.validity.badInput) return stop()
            // Why it was refused before is not true of what is sent now.
            close()
            field.sent = true
            field.input.disabled = true
            const typed = asDay ? dayOf(input.value) : input.value
            say(JSON.stringify({ part: nameOf(field.cell), typed }))
        }
        // A day typed as text, in the order this Mac writes days, as the sheet
        // keeps it. What is no day stays as it is, for the service to say so.
        const dayOf = text => {
            const numbers = text.trim().match(/^(\d{1,4})\D+(\d{1,2})\D+(\d{1,4})$/)?.slice(1)
            if (!numbers) return text
            const here = new Intl.DateTimeFormat(undefined, { dateStyle: 'short' })
                .formatToParts(new Date()).map(part => part.type)
                .filter(type => ['year', 'month', 'day'].includes(type))
            const order = numbers[0].length > 2 ? ['year', 'month', 'day'] : here
            const [year, month, day] = ['year', 'month', 'day'].map(type => numbers[order.indexOf(type)])
            const full = year.length < 3 ? 2000 + Number(year) : year
            return `${full}-${month.padStart(2, '0')}-${day.padStart(2, '0')}`
        }
        const edit = (cell, typed) => {
            if (field) return
            close()
            lamplighter.comments?.letGo()
            const kind = cell.dataset.edit
            // The Mac's own field for a day takes no key that was typed before
            // it was there, so a day begun with a key is typed as text.
            const asDay = kind === 'date' && typed !== undefined
            const input = made(kind === 'choice' ? 'select' : 'input')
            if (kind === 'choice') {
                const head = cell.closest('table').tHead.rows[0].cells[cell.cellIndex]
                input.append(head.querySelector('template').content.cloneNode(true))
            } else {
                input.type = kind === 'date' && !asDay ? 'date' : 'text'
            }
            input.setAttribute('aria-label', cell.closest('table').tHead.rows[0]
                .cells[cell.cellIndex].firstChild?.textContent ?? '')
            const first = kind === 'date' ? cell.dataset.day ?? '' : cell.textContent
            input.value = first
            const over = cell.parentElement.previousElementSibling?.dataset.part
            field = {
                cell, input, first, over, asDay, before: [...cell.childNodes], sent: false,
            }
            // The text stays under the field, so no column changes its width.
            const under = made('span', cell.textContent, 'under')
            cell.replaceChildren(under, input)
            input.focus()
            if (typed !== undefined && kind !== 'choice') input.value = typed
            else input.select?.()
            input.addEventListener('blur', () => save())
        }
        const beside = (cell, key) => {
            const row = cell.parentElement, at = cell.cellIndex
            const step = { ArrowLeft: -1, ArrowRight: 1 }[key]
            if (step) {
                let next = row.cells[at + step]
                while (next && !next.dataset.edit) next = row.cells[next.cellIndex + step]
                return next
            }
            const other = key === 'ArrowUp' ? row.previousElementSibling : row.nextElementSibling
            return other?.cells[at]
        }

        // The cell or tick before or after this one, over the rows' ends.
        const onward = (cell, back) => {
            const cells = [...cell.closest('table')
                .querySelectorAll('td[data-edit], .tick:enabled')]
            return cells[cells.indexOf(cell) + (back ? -1 : 1)]
        }
        const goTo = next => {
            if (next.classList.contains('tick')) next.focus()
            else edit(next)
        }
        const turn = tick => {
            const typed = String(tick.getAttribute('aria-checked') !== 'true')
            tick.setAttribute('aria-checked', typed)
            say(JSON.stringify({ part: tick.dataset.part, typed }))
        }
        // Tab saves the cell and opens the one after it, with Shift the one before.
        const tab = back => {
            const { cell, input, first } = field
            if (input.value !== first) return sendOn(back)
            const next = onward(cell, back)
            stop()
            if (next) goTo(next)
        }
        // The cell keeps the keys while it is saved: a field that takes none
        // would let them go.
        const sendOn = back => {
            save()
            if (!field) return
            field.back = back
            field.cell.focus()
        }
        // What a key does in the field, or in a cell that is only chosen. It is
        // also how the keys typed ahead are typed.
        const typeKey = (key, back) => {
            const tick = document.activeElement?.closest('.tick')
            if (!field && tick) {
                const next = ['Tab', 'Enter'].includes(key) && onward(tick, back)
                if (next) goTo(next)
                if (key === ' ') turn(tick)
            } else if (!field) {
                const cell = document.activeElement?.closest('td[data-edit]')
                if (cell && key !== 'Tab') edit(cell, key === 'Enter' ? undefined : key)
            } else if (field.sent) ahead.push([key, back])
            else if (key === 'Enter') sendOn()
            else if (key === 'Tab') tab(back)
            else if (field.input.type === 'text') {
                const { selectionStart, selectionEnd } = field.input
                field.input.setRangeText(key, selectionStart, selectionEnd, 'end')
            } else if (field.input.type === 'date') {
                const { cell } = field
                stop()
                edit(cell, key)
            }
        }
        // Where the owner goes on once a cell is saved: at the cell they pressed
        // meanwhile, or the one a key leads to. What was typed in the empty row
        // is in the row over it by then, unless another change came first.
        const goOn = (part, { over, back }, pressedCell) => {
            const cell = parted(part), keys = ahead
            ahead = []
            if (!cell) return
            const row = cell.dataset.new ? cell.parentElement.previousElementSibling : null
            if (cell.dataset.new && (!row || row.dataset.part === over)) return cell.focus()
            const typed = row ? row.cells[cell.cellIndex] : cell
            const other = pressedCell && parted(pressedCell)
            if (other) return (row && other.dataset.new ? row.cells[other.cellIndex] : other).focus()
            const next = back === undefined ? null : onward(typed, back)
            if (next) goTo(next)
            else (row ? beside(typed, 'ArrowRight') ?? typed : typed).focus()
            for (const [key, back] of keys) typeKey(key, back)
        }

        // What a field holds, to open it with again once the page is drawn anew.
        const heldBy = ({ cell, input, asDay, back }) =>
            ({ part: nameOf(cell), typed: input.value, asDay, back })
        const reopen = ({ part, typed, asDay, back }) => {
            const cell = parted(part)
            if (!cell) return
            edit(cell, asDay ? typed : undefined)
            if (!field) return
            field.input.value = typed
            field.back = back
        }
        const sayWhy = given => {
            const about = parted(given.part)
            if (!about) return
            place([made('p', given.why)], about)
            refusal = given
        }

        const askBehind = button => {
            pressed = button
            button.setAttribute('aria-expanded', 'true')
            say(JSON.stringify({ part: button.dataset.part }))
        }
        // The mouse goes down, which saves the cell one was in, and comes up as a
        // click. A cell can be refused in between, and its reason must stay.
        let refusedBefore = null
        addEventListener('mousedown', () => { refusedBefore = refusal }, true)
        addEventListener('click', event => {
            if (!event.isTrusted || card?.contains(event.target)) return
            const button = event.target.closest?.('button[data-part]')
            const again = button && button === pressed
            if (refusal && refusal !== refusedBefore && !event.target.closest?.('button')) return
            close()
            const row = event.target.closest?.('button[data-row]')?.dataset.row
            if (row) return say(JSON.stringify({ part: row, deletes: true }))
            const empty = event.target.closest?.('td[data-new]')
            if (empty) return edit(empty)
            if (!button || again) return
            if (button.classList.contains('tick')) {
                return turn(button)
            }
            askBehind(button)
            // What is behind it shows, and what you write next is about it.
            lamplighter.comments?.press(button)
        })
        addEventListener('dblclick', event => {
            const cell = event.target.closest?.('td[data-edit]')
            if (event.isTrusted && cell) edit(cell)
        })
        // A key while the cell is saved, unless the owner went elsewhere.
        const waits = event => {
            if (document.activeElement !== field.cell) return
            if (event.metaKey || event.ctrlKey || event.altKey) return
            event.preventDefault()
            if (event.key === 'Backspace' && ahead.at(-1)?.[0].length === 1) ahead.pop()
            if (['Tab', 'Enter'].includes(event.key) || event.key.length === 1) {
                typeKey(event.key, event.shiftKey)
            }
        }
        addEventListener('keydown', event => {
            if (!event.isTrusted || event.isComposing) return
            if (field) {
                if (field.sent) return waits(event)
                if (performance.now() < deafUntil && event.key.length === 1) {
                    deafUntil = performance.now() + DEAF_MS
                    return event.preventDefault()
                }
                if (event.key === 'Enter') {
                    event.preventDefault()
                    return field.input.validity.badInput || typeKey('Enter')
                }
                if (event.key === 'Escape') { close(); return stop() }
                // In a day half typed, Tab goes from the month to the day.
                const goes = event.key === 'Tab' && !field.input.validity.badInput
                const last = field.input.value === field.first
                    && !onward(field.cell, event.shiftKey)
                if (goes && !last) { event.preventDefault(); tab(event.shiftKey) }
                return
            }
            if (event.key === 'Escape') return close()
            const tick = event.target.closest?.('.tick')
            // Return goes on as it does from a cell. A button would be pressed by it.
            const goes = event.key === 'Tab' ? tick && onward(tick, event.shiftKey)
                : event.key === 'Enter' && tick
            if (goes) {
                event.preventDefault()
                return typeKey(event.key, event.key === 'Tab' && event.shiftKey)
            }
            const cell = event.target.closest?.('td[data-edit]')
            if (!cell || event.metaKey || event.ctrlKey || event.altKey) return
            if (event.key.startsWith('Arrow')) {
                const next = beside(cell, event.key)
                if (next) { event.preventDefault(); next.focus() }
            } else if (event.key === 'Enter' || event.key.length === 1) {
                event.preventDefault()
                typeKey(event.key)
            }
        })

        // Tab goes to the first cell of each table, and the arrows go on.
        const reach = () => {
            for (const table of document.querySelectorAll('main table')) {
                table.querySelector('td[data-edit]')?.setAttribute('tabindex', '0')
            }
        }
        addEventListener('DOMContentLoaded', reach)

        return {
            keyboardLeft: () => save(),
            // The card of a number, unless another was pressed meanwhile.
            behind: text => {
                const given = JSON.parse(text)
                if (pressed?.dataset.part !== given.part) return
                const inside = [made('h2', given.title)]
                for (const each of given.parts) {
                    if (each.words !== null) {
                        const line = made('h3')
                        line.append(made('span', each.words), made('span', each.shown))
                        inside.push(line)
                    }
                    if (each.rows.length) inside.push(tableOf(each.columns, each.rows))
                    if (each.more !== null) inside.push(made('p', each.more, 'quiet'))
                }
                inside.push(...given.from.map(words => made('p', words, 'quiet')))
                place(inside, pressed)
            },
            // Why something didn't work, under it. What was typed stays.
            refused: text => {
                const given = JSON.parse(text)
                const about = parted(given.part)
                ahead = []
                if (!about) return
                if (lately?.part === given.part && field?.cell !== about) {
                    // The sheet was drawn anew meanwhile, and the field went with it.
                    stop()
                    reopen(lately)
                    lately = null
                    if (field) field.sent = true
                }
                if (field?.cell === about) {
                    field.sent = false
                    field.input.disabled = false
                    field.input.focus()
                    if (field.back !== undefined) deafUntil = performance.now() + DEAF_MS
                } else if (about.classList.contains('tick')) {
                    const on = about.getAttribute('aria-checked') === 'true'
                    about.setAttribute('aria-checked', String(!on))
                }
                sayWhy(given)
            },
            // The sheet as it is now. What is being typed goes on.
            fill: text => {
                const sent = field?.sent ? field : null
                const at = document.activeElement?.closest('td[data-edit]')
                const pressedCell = sent && at && at !== sent.cell ? nameOf(at) : null
                const typing = field && !field.sent ? heldBy(field) : null
                if (sent) lately = heldBy(sent)
                const why = refusal
                const behind = pressed?.dataset.part
                const tick = document.activeElement?.closest('.tick')?.dataset.part
                field = null
                close()
                document.querySelector('main').innerHTML = text
                // A number pressed just before is asked about anew. The page is told
                // its sheet once it has opened, and again after each change.
                if (behind && parted(behind)) askBehind(parted(behind))
                if (typing && parted(typing.part)) {
                    reopen(typing)
                } else if (sent) goOn(nameOf(sent.cell), sent, pressedCell)
                else if (tick) parted(tick)?.focus()
                reach()
                if (why) sayWhy(why)
            },
        }
        """#
}
