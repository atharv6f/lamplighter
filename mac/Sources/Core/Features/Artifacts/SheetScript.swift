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
    /// Took a row or a mark out, by its id.
    case deleted(String)
    /// Wants to choose a color for a row, or for a mark, by its id.
    case askedColors(String)
    /// Chose a color for a row alone.
    case coloredRow(String, RowColor)
    /// Chose a color for every row that says the same in a column as this one.
    case coloredAlike(row: String, column: String, SheetColor)
    /// Chose another color for a mark.
    case coloredMark(String, SheetColor)
    /// Pressed a column's name, to choose which rows show and in what order.
    case askedView(column: String)
    /// Chose the order of the rows, by a column. Nil is the one they were added in.
    case sorted(column: String, down: Bool?)
    /// Chose which rows show, by a column. A table's id takes every filter off.
    case filtered(String, RowsChosen)

    /// What a row can say of its own color.
    public enum RowColor: Sendable, Equatable {
        /// This one, whatever its table's marks say.
        case its(SheetColor)
        /// None, whatever they say.
        case none
        /// What they say.
        case asMarks
    }

    /// Reads what the script said. It gives nil for what no part of these
    /// tables could have said, since the page's words may be a model's.
    public init?(_ text: String, in tables: [ShownTable]) {
        guard let said = try? JSONDecoder().decode(Said.self, from: Data(text.utf8)) else {
            return nil
        }
        let ids = said.part.split(separator: ".", omittingEmptySubsequences: false)
            .map(String.init)
        if said.deletes == true || said.colors == true || said.color != nil {
            guard let found = Self.aboutColorsOrTheWhole(said, in: tables) else { return nil }
            self = found
            return
        }
        if said.isAboutTheView {
            guard let found = Self.aboutTheView(said, in: tables) else { return nil }
            self = found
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

    /// What was said of a whole row or a mark: take it out, or color it.
    private static func aboutColorsOrTheWhole(_ said: Said, in tables: [ShownTable]) -> Self? {
        let table = tables.first { $0.rows.contains { $0.id == said.part } }
        let isMark = tables.contains { $0.marks.contains { $0.id == said.part } }
        guard table != nil || isMark else { return nil }
        if said.deletes == true { return .deleted(said.part) }
        guard let word = said.color else { return .askedColors(said.part) }
        let color = SheetColor(rawValue: word)
        if isMark { return color.map { .coloredMark(said.part, $0) } }
        if let column = said.alike {
            guard let color, table?.columns.contains(where: { $0.id == column }) == true else {
                return nil
            }
            return .coloredAlike(row: said.part, column: column, color)
        }
        if let color { return .coloredRow(said.part, .its(color)) }
        switch word {
        case "none": return .coloredRow(said.part, .none)
        case "marks": return .coloredRow(said.part, .asMarks)
        default: return nil
        }
    }

    /// What was said of a column's name, or of a filter over the table.
    private static func aboutTheView(_ said: Said, in tables: [ShownTable]) -> Self? {
        let isColumn = tables.contains { $0.columns.contains { $0.id == said.part } }
        if said.all == true {
            let isTable = tables.contains { $0.id == said.part }
            return isColumn || isTable ? .filtered(said.part, .all) : nil
        }
        guard isColumn else { return nil }
        if said.view == true { return .askedView(column: said.part) }
        switch said.sort {
        case "up": return .sorted(column: said.part, down: false)
        case "down": return .sorted(column: said.part, down: true)
        case "none": return .sorted(column: said.part, down: nil)
        case nil: break
        default: return nil
        }
        if let words = said.words { return .filtered(said.part, .words(words)) }
        if let during = said.during {
            let isKnown = SheetWords.periods.contains { $0.name == during }
            return isKnown ? .filtered(said.part, .during(during)) : nil
        }
        guard let from = said.from, let to = said.to else { return nil }
        return .filtered(said.part, .range(from: from, to: to))
    }

    private struct Said: Decodable {
        private enum CodingKeys: String, CodingKey {
            case part, typed, deletes, colors, color, alike, view, sort, during, from, to, all
            case words = "is"
        }

        let part: String
        let typed: String?
        let deletes: Bool?
        /// Asks for the colors to choose from.
        let colors: Bool?
        /// The color chosen, `none` or `marks`.
        let color: String?
        /// The column whose rows that say the same are colored too.
        let alike: String?
        /// Asks for what one can choose of a column's rows.
        let view: Bool?
        /// The order chosen: `up`, `down` or `none`.
        let sort: String?
        /// The words of the cells whose rows show.
        let words: [String]?
        let during: String?
        let from: String?
        let to: String?
        /// Shows all rows again.
        let all: Bool?

        var isAboutTheView: Bool {
            view == true || all == true || sort != nil || words != nil || during != nil
                || from != nil
        }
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

    /// The change of a row's own color. A row with no color of its own is
    /// colored by its table's marks, and `none` keeps them off it.
    static func rowText(_ color: SheetSaid.RowColor) -> String {
        let said: Json =
            switch color {
            case .its(let color): .string(color.rawValue)
            case .none: .string("none")
            case .asMarks: .null
            }
        return encoded(.object(["_mark": said]))
    }

    /// The text that adds a mark. One with the same name is changed instead.
    static func newMarkText(_ rows: RowsAlike, _ color: SheetColor) -> String {
        let mark: Json = .object([
            "name": .string(rows.name), "color": .string(color.rawValue),
            "formula": .string(rows.formula),
        ])
        return encoded(.object(["marks": .array([mark])]))
    }

    /// The change of a mark's color.
    static func markText(_ color: SheetColor) -> String {
        encoded(.object(["color": .string(color.rawValue)]))
    }

    /// What `colors` takes for a row: the card one chooses its color from.
    static func colorsCard(_ row: ShownTable.Row, of table: ShownTable, alike: [RowsAlike])
        -> String
    {
        var does: [Json] = []
        if row.mark != nil {
            // With no mark that could color it, a row need not say that none may.
            // It would stay plain under one that comes later.
            let none = table.marks.isEmpty ? "marks" : "none"
            does.append(button(SheetWords.noColor, says: ["part": row.id, "color": none]))
        }
        if row.ownMark, !table.marks.isEmpty {
            does.append(button(SheetWords.asTheMarks, says: ["part": row.id, "color": "marks"]))
        }
        let choices = alike.map {
            Json.object([
                "column": .string($0.column),
                "words": .string(SheetWords.everyRow(where: $0.words)),
            ])
        }
        return colorsCard(
            row.id, title: SheetWords.colorThisRow.text, now: row.mark, alike: choices, does: does)
    }

    /// What `colors` takes for a mark.
    static func colorsCard(_ mark: ShownTable.Mark) -> String {
        let off = button(SheetWords.takeColorOff, says: ["part": mark.id], deletes: true)
        return colorsCard(mark.id, title: mark.name, now: mark.color, alike: [], does: [off])
    }

    private static func colorsCard(
        _ part: String, title: String, now: SheetColor?, alike: [Json], does: [Json]
    ) -> String {
        let colors = SheetColor.allCases.map {
            Json.object([
                "color": .string($0.rawValue), "words": .string(SheetWords.name(of: $0).text),
                "now": .bool($0 == now),
            ])
        }
        return encoded(
            .object([
                "part": .string(part), "title": .string(title), "colors": .array(colors),
                "only": .string(SheetWords.onlyThisRow.text), "alike": .array(alike),
                "does": .array(does),
            ]))
    }

    /// A button in the card, and what the script says when it is pressed.
    private static func button(_ words: AppWords, says: [String: String], deletes: Bool = false)
        -> Json
    {
        var said = says.mapValues(Json.string)
        if deletes { said["deletes"] = .bool(true) }
        return .object(["words": .string(words.text), "says": .object(said)])
    }

    /// What `behind` takes: the card under a pressed number.
    /// `tabs` are the artifact's, for those with the rows it counts.
    public static func card(
        _ part: String, _ found: SheetBehindReturns, tabs: [ArtifactTab] = []
    ) -> String {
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
                "tabs": .array(
                    tabs.filter { found.otherTabs.contains($0.id) }.map {
                        .object([
                            "tab": .string($0.id.rawValue),
                            "words": .string(TabWords.open($0.name)),
                        ])
                    }),
            ]))
    }

    /// What `refused` takes: why a cell wasn't saved, or a number not worked out.
    /// With `underName` it stands under the column's name, and not under its total.
    public static func why(_ part: String, _ words: String, underName: Bool = false) -> String {
        encoded(
            .object([
                "part": .string(part), "why": .string(words), "under_name": .bool(underName),
            ]))
    }

    static func encoded(_ value: Json) -> String {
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
        // Whether more was chosen in the card of a column's name since it was asked for.
        let outdated = false
        // The cell that was being saved when the sheet was last drawn anew. That may
        // be another's change, and this cell may still be refused.
        let lately = null
        // Until when keys are let go. Whoever types without looking types on
        // after a cell was refused, and those keys were for the next one.
        let deafUntil = 0
        // Whether the keyboard is in another part of the app, such as the chat, and
        // where in the sheet one was then. An element that gets the focus takes the
        // keyboard with it, and what one types in the chat would go in a cell.
        let isAway = false, left = null
        const here = () => isAway ? left : document.activeElement
        const goIn = element => {
            if (isAway) left = element ?? left
            else element?.focus({ preventScroll: element.closest('.card') !== null })
        }
        const leave = () => {
            if (!isAway) left = document.activeElement
            isAway = true
        }
        // Back in the sheet one goes on where the sheet has come to meanwhile, unless
        // the page has the focus somewhere else by now.
        const comeBack = () => {
            if (!isAway) return
            isAway = false
            const now = document.activeElement
            // No scrolling: a press that brought one back would land elsewhere.
            if (left?.isConnected && (now.contains(left) || left.contains(now)))
                left.focus({ preventScroll: true })
        }
        addEventListener('focus', event => { if (event.target === window) comeBack() })
        for (const kind of ['mousedown', 'keydown'])
            addEventListener(kind, event => { if (event.isTrusted) comeBack() }, true)
        // What opens the card with the colors, for a row or a mark.
        const opener = part => document.querySelector(`[data-colors="${CSS.escape(part)}"]`)
        // What opens the card of a column's name.
        const viewer = part => document.querySelector(`[data-view="${CSS.escape(part)}"]`)
            ?? document.querySelector(`[data-showall="${CSS.escape(part)}"]`)
        // A column's name and its total have the same id: the total is what one
        // can press.
        const parted = part => {
            const id = CSS.escape(part)
            return document.querySelector(`button[data-part="${id}"]`)
                ?? document.querySelector(`[data-part="${id}"], [data-new="${id}"]`)
                ?? opener(part)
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
            // Who chose with the keys goes on where the card was opened.
            if (card?.contains(here())) goIn(pressed)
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
            // A field of the card is left only by the click. Else the page could be
            // drawn anew between the mouse going down and up, and the click be lost.
            card.addEventListener('mousedown', event => {
                if (event.target.closest('button')) event.preventDefault()
            })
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
            const isIn = cell.contains(here())
            cell.replaceChildren(...before)
            if (isIn) goIn(cell)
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
            const there = new Set([...cell.closest('tbody').rows].map(row => row.dataset.part))
            field = {
                cell, input, first, there, asDay, before: [...cell.childNodes], sent: false,
            }
            // The text stays under the field, so no column changes its width.
            const under = made('span', cell.textContent, 'under')
            cell.replaceChildren(under, input)
            goIn(input)
            if (typed !== undefined && kind !== 'choice') input.value = typed
            else input.select?.()
            input.addEventListener('blur', () => {
                // Only when the whole page lost the keyboard is the field still in it.
                if (document.activeElement === input) leave()
                save()
            })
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
            if (next.classList.contains('tick')) goIn(next)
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
            goIn(field.cell)
        }
        // What a key does in the field, or in a cell that is only chosen. It is
        // also how the keys typed ahead are typed.
        const typeKey = (key, back) => {
            const tick = here()?.closest('.tick')
            if (!field && tick) {
                const next = ['Tab', 'Enter'].includes(key) && onward(tick, back)
                if (next) goTo(next)
                if (key === ' ') turn(tick)
            } else if (!field) {
                const cell = here()?.closest('td[data-edit]')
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
        // is in a new row by then, which may be anywhere in a sorted table.
        const goOn = (part, { there, back }, pressedCell) => {
            const cell = parted(part), keys = ahead
            ahead = []
            if (!cell) return
            const row = !cell.dataset.new ? null : [...cell.closest('tbody').rows]
                .findLast(row => row.dataset.part && !there.has(row.dataset.part))
            if (cell.dataset.new && !row) return goIn(cell)
            const typed = row ? row.cells[cell.cellIndex] : cell
            const other = pressedCell && parted(pressedCell)
            if (other) return goIn(row && other.dataset.new ? row.cells[other.cellIndex] : other)
            const next = back === undefined ? null : onward(typed, back)
            if (next) goTo(next)
            else goIn(row ? beside(typed, 'ArrowRight') ?? typed : typed)
            for (const [key, back] of keys) typeKey(key, back)
            // Nobody is there to go on in the field that these keys opened.
            if (isAway) save()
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
            const about = given.under_name ? viewer(given.part) : parted(given.part)
            if (!about) return
            place([made('p', given.why)], about)
            refusal = given
        }

        const askBehind = button => {
            pressed = button
            button.setAttribute('aria-expanded', 'true')
            say(JSON.stringify({ part: button.dataset.part }))
        }
        const askColors = button => {
            pressed = button
            button.setAttribute('aria-expanded', 'true')
            say(JSON.stringify({ part: button.dataset.colors, colors: true }))
        }
        const askView = button => {
            pressed = button
            button.setAttribute('aria-expanded', 'true')
            outdated = false
            say(JSON.stringify({ part: button.dataset.view, view: true }))
        }
        // The card under a column's name says this, and stays: one often picks more.
        const tellFilter = (part, said) => {
            outdated = true
            say(JSON.stringify({ part, ...said }))
        }
        // The choices with a box each. With no filter all are ticked, and the first
        // press picks that one alone, as one mostly wants to see one kind.
        const choicesOf = given => {
            const list = made('div', '', 'choices'), all = given.choices
            list.append(...all.map((choice, at) => {
                const button = made('button')
                button.append(made('span', choice.words), made('small', choice.count))
                button.setAttribute('role', 'checkbox')
                button.setAttribute('aria-checked', String(choice.on))
                button.dataset.at = `choice ${at}`
                button.addEventListener('click', event => {
                    if (!event.isTrusted) return
                    if (given.filtered) choice.on = !choice.on
                    else for (const each of all) each.on = each === choice
                    const on = all.filter(each => each.on)
                    const none = !on.length || (on.length === all.length && given.more === null)
                    if (none) for (const each of all) each.on = true
                    given.filtered = !none
                    list.querySelectorAll('button').forEach((box, at) =>
                        box.setAttribute('aria-checked', String(all[at].on)))
                    tellFilter(given.part,
                        none ? { all: true } : { is: on.map(each => each.says) })
                })
                return button
            }))
            if (given.more !== null) list.append(made('p', given.more, 'quiet'))
            return list
        }
        const findIn = (list, given) => {
            const input = made('input', '', 'find')
            input.type = 'search'
            input.placeholder = given.find
            input.setAttribute('aria-label', given.find)
            input.dataset.at = 'find'
            input.addEventListener('input', () => {
                const typed = input.value.trim().toLocaleLowerCase()
                list.querySelectorAll('button').forEach((box, at) => {
                    const words = given.choices[at].words.toLocaleLowerCase()
                    box.style.display = words.includes(typed) ? '' : 'none'
                })
            })
            return input
        }
        const endsOf = given => {
            const inputs = given.ends.map(({ name, words, value }) => {
                const input = made('input')
                input.type = given.kind
                input.step = 'any'
                input.name = name
                input.value = value
                input.dataset.at = name
                input.setAttribute('aria-label', words)
                return input
            })
            let sent = given.ends.map(({ value }) => value), byKeys = false
            const send = () => {
                // Half a day or half a number is not sent.
                if (inputs.some(each => each.validity.badInput)) return
                const [from, to] = inputs.map(each => each.value)
                if (from === sent[0] && to === sent[1]) return
                sent = [from, to]
                tellFilter(given.part, { from, to })
            }
            for (const input of inputs) {
                input.addEventListener('keydown', event => {
                    if (event.key === 'Enter') return send()
                    if (event.key === 'Escape') inputs.forEach((each, at) => { each.value = sent[at] })
                    byKeys = true
                })
                // A day being typed is a full day after its first digits already, so
                // only one picked with the mouse is taken before the field is left.
                input.addEventListener('change', () => byKeys || send())
                input.addEventListener('blur', send)
            }
            return inputs.map((input, at) => {
                const line = made('div', given.ends[at].words, 'limit')
                line.append(input)
                return line
            })
        }
        // A button of the card with the colors. It closes the card and says this.
        const choose = (button, said) => {
            button.addEventListener('click', event => {
                if (!event.isTrusted) return
                close()
                say(JSON.stringify(said()))
            })
            return button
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
            const openBefore = pressed
            close()
            const colors = event.target.closest?.('button[data-colors]')
            if (colors) return colors === openBefore || askColors(colors)
            const name = event.target.closest?.('button[data-view]')
            if (name) {
                if (name === openBefore) return
                askView(name)
                // What you write next is about the column.
                return lamplighter.comments?.press(name)
            }
            const off = event.target.closest?.('button[data-showall]')?.dataset.showall
            if (off) return say(JSON.stringify({ part: off, all: true }))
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
                if (next) { event.preventDefault(); goIn(next) }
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
            keyboardLeft: () => { leave(); save() },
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
                inside.push(...given.tabs.map(({ tab, words }) =>
                    choose(made('button', words, 'does'), () => ({ tab }))))
                place(inside, pressed)
            },
            // The card to choose a color from, unless another was pressed meanwhile.
            colors: text => {
                const given = JSON.parse(text)
                if (pressed?.dataset.colors !== given.part) return
                const which = made('select')
                which.setAttribute('aria-label', given.title)
                which.append(new Option(given.only, ''),
                    ...given.alike.map(({ words, column }) => new Option(words, column)))
                const swatches = made('div', '', 'swatches')
                swatches.append(...given.colors.map(({ color, words, now }) => {
                    const button = made('button')
                    button.dataset.color = color
                    button.title = words
                    button.setAttribute('aria-label', words)
                    button.setAttribute('aria-pressed', String(now))
                    return choose(button, () =>
                        ({ part: given.part, color, alike: which.value || undefined }))
                }))
                const inside = [made('h2', given.title)]
                if (given.alike.length) inside.push(which)
                inside.push(swatches, ...given.does.map(({ words, says }) =>
                    choose(made('button', words, 'does'), () => says)))
                place(inside, pressed)
                goIn(card.querySelector('select, button'))
            },
            // The card to choose from which rows show, and in what order.
            view: text => {
                const given = JSON.parse(text)
                // After a further choice the page is filled and asks once more.
                if (pressed?.dataset.view !== given.part || outdated) return
                // The one that is there is only brought up to date: where one was
                // in it, and what one looked for, stays.
                const old = card?.dataset.of === given.part ? card : null
                const at = old?.contains(here()) && here().dataset.at
                const scrolled = old?.querySelector('.choices')?.scrollTop ?? 0
                const looked = old?.querySelector('.find')?.value ?? ''
                const inside = [made('h2', given.title), ...given.does.map(({ words, sort, now }) => {
                    const button = made('button', words, 'does')
                    button.setAttribute('aria-pressed', String(now))
                    return choose(button, () => ({ part: given.part, sort }))
                })]
                const list = given.choices.length ? choicesOf(given) : null
                const find = list && given.choices.length > 10 ? findIn(list, given) : null
                if (find) inside.push(find)
                if (list) inside.push(list)
                if (given.periods.length) {
                    const days = made('div', '', 'choices')
                    days.append(...given.periods.map(({ words, during, on }) => {
                        const button = made('button')
                        button.append(made('span', words))
                        button.setAttribute('role', 'checkbox')
                        button.setAttribute('aria-checked', String(on))
                        button.dataset.at = during
                        button.addEventListener('click', event => {
                            if (event.isTrusted) tellFilter(given.part, on ? { all: true } : { during })
                        })
                        return button
                    }))
                    inside.push(days)
                }
                inside.push(...endsOf(given))
                if (given.filtered) {
                    inside.push(choose(made('button', given.all, 'does'),
                        () => ({ part: given.part, all: true })))
                }
                place(inside, pressed)
                card.dataset.of = given.part
                if (find && looked) {
                    find.value = looked
                    find.dispatchEvent(new Event('input'))
                }
                if (list) list.scrollTop = scrolled
                const back = at && card.querySelector(`[data-at="${CSS.escape(at)}"]`)
                if (back) goIn(back)
                else if (!old) goIn(card.querySelector('button'))
            },
            // Why something didn't work, under it. What was typed stays.
            refused: text => {
                const given = JSON.parse(text)
                const about = parted(given.part)
                ahead = []
                if (given.under_name) return sayWhy(given)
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
                    goIn(field.input)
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
                const at = here()?.closest('td[data-edit]')
                const pressedCell = sent && at && at !== sent.cell ? nameOf(at) : null
                const typing = field && !field.sent ? heldBy(field) : null
                if (sent) lately = heldBy(sent)
                const why = refusal
                const behind = pressed?.dataset.part, colors = pressed?.dataset.colors
                const view = pressed?.dataset.view
                // The card of a column's name stays while its rows change under it.
                const open = view && card?.dataset.of === view ? card : null
                const inOpen = open?.contains(here()) && here().dataset.at
                const lists = open?.querySelector('.choices')?.scrollTop ?? 0
                const kept = here()?.dataset.colors
                const tick = here()?.closest('.tick')?.dataset.part
                field = null
                close()
                document.querySelector('main').innerHTML = text
                // A number pressed just before is asked about anew. The page is told
                // its sheet once it has opened, and again after each change.
                if (behind && parted(behind)) askBehind(parted(behind))
                if (colors && opener(colors)) askColors(opener(colors))
                if (view && !why && viewer(view)) {
                    if (open) {
                        document.querySelector('main').append(open)
                        card = open
                        if (lists) open.querySelector('.choices').scrollTop = lists
                        if (inOpen) goIn(open.querySelector(`[data-at="${CSS.escape(inOpen)}"]`))
                    }
                    askView(viewer(view))
                }
                if (typing && parted(typing.part)) {
                    reopen(typing)
                } else if (sent) goOn(nameOf(sent.cell), sent, pressedCell)
                else if (tick) goIn(parted(tick))
                else if (kept) goIn(opener(kept))
                reach()
                if (why) sayWhy(why)
            },
        }
        """#
}
