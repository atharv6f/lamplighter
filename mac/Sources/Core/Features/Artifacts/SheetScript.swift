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
        let card = null, pressed = null, field = null
        const parted = part => document.querySelector(
            `[data-part="${CSS.escape(part)}"], [data-new="${CSS.escape(part)}"]`)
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
            card = pressed = null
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
            cell.replaceChildren(...before)
            cell.focus()
        }
        const save = () => {
            if (!field || field.sent) return
            if (field.input.value === field.first) return stop()
            field.sent = true
            field.input.disabled = true
            say(JSON.stringify({ part: nameOf(field.cell), typed: field.input.value }))
        }
        const edit = (cell, typed) => {
            if (field) return
            close()
            lamplighter.comments?.letGo()
            const kind = cell.dataset.edit
            const input = made(kind === 'choice' ? 'select' : 'input')
            if (kind === 'choice') {
                const head = cell.closest('table').tHead.rows[0].cells[cell.cellIndex]
                input.append(head.querySelector('template').content.cloneNode(true))
            } else {
                input.type = kind === 'date' ? 'date' : 'text'
            }
            input.setAttribute('aria-label', cell.closest('table').tHead.rows[0]
                .cells[cell.cellIndex].firstChild?.textContent ?? '')
            const first = kind === 'date' ? cell.dataset.day ?? '' : cell.textContent
            input.value = first
            field = { cell, input, first, before: [...cell.childNodes], sent: false }
            // The text stays under the field, so no column changes its width.
            const under = made('span', cell.textContent, 'under')
            cell.replaceChildren(under, input)
            input.focus()
            if (typed !== undefined && kind !== 'date' && kind !== 'choice') input.value = typed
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

        // A row was added: its next cell, or the one just typed when it was the last.
        const goesOn = cell => {
            const added = cell?.dataset.new && cell.parentElement.previousElementSibling
            const typed = added?.cells[cell.cellIndex]
            return typed && (beside(typed, 'ArrowRight') ?? typed)
        }

        const askBehind = button => {
            pressed = button
            button.setAttribute('aria-expanded', 'true')
            say(JSON.stringify({ part: button.dataset.part }))
        }
        addEventListener('click', event => {
            if (!event.isTrusted || card?.contains(event.target)) return
            const button = event.target.closest?.('button[data-part]')
            const again = button && button === pressed
            close()
            const row = event.target.closest?.('button[data-row]')?.dataset.row
            if (row) return say(JSON.stringify({ part: row, deletes: true }))
            const empty = event.target.closest?.('td[data-new]')
            if (empty) return edit(empty)
            if (!button || again) return
            if (button.classList.contains('tick')) {
                const typed = String(button.getAttribute('aria-checked') !== 'true')
                button.setAttribute('aria-checked', typed)
                say(JSON.stringify({ part: button.dataset.part, typed }))
                return
            }
            askBehind(button)
            // What is behind it shows, and what you write next is about it.
            lamplighter.comments?.press(button)
        })
        addEventListener('dblclick', event => {
            const cell = event.target.closest?.('td[data-edit]')
            if (event.isTrusted && cell) edit(cell)
        })
        addEventListener('keydown', event => {
            if (!event.isTrusted || event.isComposing) return
            if (field) {
                if (event.key === 'Enter') { event.preventDefault(); save() }
                if (event.key === 'Escape' && !field.sent) { close(); stop() }
                return
            }
            if (event.key === 'Escape') return close()
            const cell = event.target.closest?.('td[data-edit]')
            if (!cell || event.metaKey || event.ctrlKey || event.altKey) return
            if (event.key.startsWith('Arrow')) {
                const next = beside(cell, event.key)
                if (next) { event.preventDefault(); next.focus() }
            } else if (event.key === 'Enter' || event.key.length === 1) {
                event.preventDefault()
                edit(cell, event.key === 'Enter' ? undefined : event.key)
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
                if (!about) return
                if (field?.cell === about) {
                    field.sent = false
                    field.input.disabled = false
                    field.input.focus()
                } else if (about.classList.contains('tick')) {
                    const on = about.getAttribute('aria-checked') === 'true'
                    about.setAttribute('aria-checked', String(!on))
                }
                place([made('p', given.why)], about)
            },
            // The sheet as it is now. What is being typed goes on.
            fill: text => {
                const part = field?.sent ? nameOf(field.cell) : null
                const typing = field && !field.sent
                    ? { part: nameOf(field.cell), typed: field.input.value } : null
                const behind = pressed?.dataset.part
                field = null
                close()
                document.querySelector('main').innerHTML = text
                // A number pressed just before is asked about anew. The page is told
                // its sheet once it has opened, and again after each change.
                if (behind && parted(behind)) askBehind(parted(behind))
                if (typing && parted(typing.part)) {
                    edit(parted(typing.part))
                    if (field) field.input.value = typing.typed
                } else if (part) (goesOn(parted(part)) ?? parted(part))?.focus()
                reach()
            },
        }
        """#
}
