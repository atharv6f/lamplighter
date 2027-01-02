// The usage page, "SetUsage" and "SetUsageLocal": the days and what is
// counted at the top, what they cost and took, a bar for each day, what of it
// took the most, and the row that opens the limits.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The usage page.
struct SetUsagePage: View {
    let context: ScreenContext
    /// What is open over the page.
    @State private var open: UsageOpen?
    /// The newest answers, drawn on while those of a new pick are on their
    /// way, so the page doesn't blink at each press.
    @State private var lastBars: UsageViewReturns?
    @State private var lastList: UsageViewReturns?

    /// The route's view line.
    static let line = ViewLine(route: .settingsUsage) { _, _, context in
        AnyView(SetUsagePage(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        _open = State(initialValue: UsageOpen(picture: context.local["usage.open"]))
    }

    var body: some View {
        @Bindable var window = SettingsWindow.of(context.navigation, local: context.local)
        let choice = window.usage
        let loader = context.source.loader
        let bars = loader.state(Calls.usageView, choice.barsRead)
        let list = loader.state(Calls.usageView, choice.listRead)
        let state = setUsageState(
            SetUsageInputs(
                choice: choice, bars: bars.or(lastBars), list: list.or(lastList),
                models: loader.state(Calls.modelList, ModelListParams())))
        PlacePage(
            SetUsageWords.title, width: .settings,
            action: {
                if case .read(let read) = state {
                    UsagePicks(
                        read: read, choice: $window.usage, open: $open, loader: loader)
                }
            },
            content: {
                switch state {
                case .loading: EmptyView()
                case .couldNotRead:
                    SettingsNotRead {
                        Task {
                            await loader.tryAgain(Calls.usageView, choice.barsRead)
                            await loader.tryAgain(Calls.usageView, choice.listRead)
                        }
                    }
                case .read(let read):
                    VStack(alignment: .leading, spacing: Space.cards) {
                        if !choice.kept.isEmpty { UsageChips(choice: $window.usage) }
                        UsageTotal(read: read, choice: $window.usage)
                        UsageBarsView(read: read, choice: $window.usage)
                    }
                    UsageListView(
                        read: read, choice: $window.usage, open: $open, context: context)
                }
                UsageLimitsLink(context: context)
            }
        )
        .holdingRead(Calls.usageView, choice.barsRead, in: loader)
        .holdingRead(Calls.usageView, choice.listRead, in: loader)
        .onChange(of: bars.answer, initial: true) { lastBars = bars.answer ?? lastBars }
        .onChange(of: list.answer, initial: true) { lastList = list.answer ?? lastList }
    }
}

/// What is open over the usage page.
enum UsageOpen: String {
    case calendar, filter, list

    /// What a picture's fixture opens.
    init?(picture value: Json?) {
        guard case .string(let name) = value else { return nil }
        self.init(rawValue: name)
    }
}

extension ReadState<UsageViewReturns> {
    /// The answer, once it came.
    fileprivate var answer: UsageViewReturns? {
        if case .loaded(let answer) = self { return answer }
        return nil
    }

    /// This, or the answer before it while this one is on its way.
    fileprivate func or(_ last: UsageViewReturns?) -> ReadState<UsageViewReturns> {
        switch self {
        case .notAsked, .loading: last.map { .loaded($0) } ?? self
        case .loaded, .failed: self
        }
    }
}

extension TextRole {
    /// What the days cost, the page's biggest number.
    fileprivate static let usageTotal = TextRole(.pageTitle, Palette.ink, oneLine: true)
    /// How long the work took, beside it.
    fileprivate static let usageTotalNote = TextRole(.body, Palette.ink3)
    /// A bar's name.
    fileprivate static let usageBar = TextRole(.small, Palette.ink3, oneLine: true)
    /// A control over the page's list, and a column's name.
    static let usageControl = TextRole(.body, Palette.ink2, oneLine: true)
    fileprivate static let usageColumn = TextRole(.body, Palette.ink3, oneLine: true)
    /// What is counted, in a menu's row and in a chip.
    static let usageName = TextRole(.body, Palette.ink)
    /// The numbers of a menu's row and of the calendar.
    static let usageRow = TextRole(.body, Palette.ink, oneLine: true)
    static let usageAmount = TextRole(.body, Palette.ink3, oneLine: true)
}

/// The days with an arrow at each side, and Filter. Each opens its list or
/// calendar over the page.
private struct UsagePicks: View {
    let read: SetUsageRead
    @Binding var choice: UsageChoice
    @Binding var open: UsageOpen?
    let loader: ReadLoader

    var body: some View {
        HStack(spacing: Space.related) {
            HStack(spacing: 0) {
                arrow(.back, SetUsageWords.earlier, by: -1)
                Button {
                    open = .calendar
                } label: {
                    control(.calendar, read.daysName)
                }
                .buttonStyle(.press(.mark(radius: Radius.control)))
                arrow(.chev, SetUsageWords.later, by: 1).disabled(!read.canGoLater)
            }
            .overlay(
                RoundedRectangle(cornerRadius: Radius.control).strokeBorder(Palette.line)
                    .allowsHitTesting(false))
            Button {
                open = .filter
            } label: {
                control(.filter, SetUsageWords.filter)
            }
            .buttonStyle(.press(.mark(radius: Radius.control)))
        }
        .menuOverPage(isOpen: open == .calendar || open == .filter) {
            let close = { open = nil }
            if open == .calendar {
                UsageCalendarMenu(read: read, choice: $choice, loader: loader, close: close)
            } else {
                UsageFilterMenu(read: read, choice: $choice, loader: loader, close: close)
            }
        }
    }

    private func arrow(_ icon: Icon, _ words: AppWords, by steps: Int) -> some View {
        IconButton(icon, words, size: .small) { choice.move(steps, today: read.today) }
    }

    private func control(_ icon: Icon, _ words: AppWords) -> some View {
        HStack(spacing: Space.related) {
            IconView(icon, size: .size14).foregroundStyle(Palette.ink3)
            Phrase(words, .usageControl)
        }
        .padding(.horizontal, Space.related)
        .frame(minHeight: 34)
        .contentShape(Rectangle())
    }
}

/// What is counted by name: a chip each, which takes it away again.
private struct UsageChips: View {
    @Binding var choice: UsageChoice

    var body: some View {
        FlowRow(spacing: Space.related) {
            ForEach(choice.kept.indices, id: \.self) { index in
                let thing = choice.kept[index]
                Button {
                    choice.toggle(thing)
                } label: {
                    HStack(spacing: Space.related) {
                        IconView(thing.icon, size: .size14).foregroundStyle(Palette.ink3)
                        UsageName(thing.name, role: .usageName)
                        IconView(.close, size: .size12).foregroundStyle(Palette.ink3)
                    }
                    .padding(.horizontal, Space.blocks)
                    .frame(minHeight: 32)
                    .background(Capsule().fill(Palette.fill))
                    .contentShape(Capsule())
                }
                .buttonStyle(.press(.mark(radius: Radius.card)))
            }
            TextLink(SetUsageWords.clear) { choice.keepEverything() }
                .frame(minHeight: 32)
        }
    }
}

/// What the days cost and how long the work took.
private struct UsageTotal: View {
    let read: SetUsageRead
    @Binding var choice: UsageChoice

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Space.related) {
            Phrase(read.total, .usageTotal)
            Phrase(read.totalNote, .usageTotalNote)
            Spacer(minLength: 0)
            if let every = read.showEveryBar {
                TextLink(every) { choice.showEveryBar() }
            }
        }
    }
}

/// The bars, each a press that shows only its days.
private struct UsageBarsView: View {
    let read: SetUsageRead
    @Binding var choice: UsageChoice
    private let tallest: CGFloat = 112

    var body: some View {
        // Many days stand closer, so each keeps a bar that can be pressed.
        let spacing = read.bars.count > 12 ? Space.inControl : Space.related
        VStack(spacing: Space.related) {
            HStack(alignment: .bottom, spacing: spacing) {
                ForEach(read.bars.indices, id: \.self) { index in bar(read.bars[index]) }
            }
            .overlay(alignment: .bottom) {
                Rectangle().fill(Palette.line).frame(height: 1).allowsHitTesting(false)
            }
            HStack(spacing: spacing) {
                ForEach(read.bars.indices, id: \.self) { index in
                    Phrase(read.bars[index].name, .usageBar)
                        .fixedSize()
                        .frame(maxWidth: .infinity)
                        // The bar over it says the same and more.
                        .accessibilityHidden(true)
                }
            }
        }
    }

    private func bar(_ bar: UsageBar) -> some View {
        Button {
            choice.press(bar, today: read.today)
        } label: {
            UnevenRoundedRectangle(
                topLeadingRadius: Space.inControl, topTrailingRadius: Space.inControl
            )
            .fill(Palette.teal.opacity(bar.isPale ? 0.28 : 1))
            .frame(maxWidth: 56)
            // Never so low that a small day looks like none.
            .frame(height: bar.height > 0 ? max(3, bar.height * tallest) : 0)
            .frame(maxWidth: .infinity)
            .frame(height: tallest + Space.related, alignment: .bottom)
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.mark(radius: Space.inControl)))
        .accessibilityLabel(Text(verbatim: bar.said.text))
        .help(Text(verbatim: bar.said.text))
    }
}

/// What took the most, by chat and job, by folder or by model.
private struct UsageListView: View {
    let read: SetUsageRead
    @Binding var choice: UsageChoice
    @Binding var open: UsageOpen?
    let context: ScreenContext
    private let numberWidth: CGFloat = 104

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            heading
            if read.rows.isEmpty {
                Phrase(SetUsageWords.nothing, .note).padding(.vertical, Space.blocks)
            }
            ForEach(read.rows.indices, id: \.self) { index in
                pressable(read.rows[index])
                    .overlay(alignment: .top) {
                        Rectangle().fill(Palette.line).frame(height: 1)
                    }
            }
            if let every = read.showEveryRow {
                TextLink(every) { choice.wholeList = true }.padding(.top, Space.blocks)
            }
        }
    }

    private var heading: some View {
        HStack(spacing: Space.blocks) {
            Button {
                open = .list
            } label: {
                HStack(spacing: Space.inControl) {
                    Phrase(SetUsageWords.by(choice.list), .usageControl)
                    IconView(.down, size: .size12).foregroundStyle(Palette.ink3)
                }
                .frame(minHeight: 34)
                .contentShape(Rectangle())
            }
            .buttonStyle(.press(.link))
            .menuOverPage(isOpen: open == .list, edge: .leading) {
                PageMenu(close: { open = nil }) {
                    ForEach(UsageList.allCases, id: \.self) { list in
                        MenuEntry(
                            SetUsageWords.by(list), mark: list == choice.list ? .chosen : .none
                        ) {
                            choice.list = list
                            choice.wholeList = false
                            open = nil
                        }
                    }
                }
            }
            Spacer(minLength: 0)
            if read.showsMoney { column(SetUsageWords.cost) }
            column(SetUsageWords.time)
            // As wide as a row's chevron.
            Color.clear.frame(width: IconSize.size14.rawValue, height: 1)
        }
    }

    private func column(_ words: AppWords) -> some View {
        Phrase(words, .usageColumn).frame(width: numberWidth, alignment: .trailing)
    }

    @ViewBuilder private func pressable(_ row: UsageListRow) -> some View {
        switch row.opens {
        case .page(let route) where context.opens(route):
            pressable(row) { context.navigation.open(route) }
        case .only:
            pressable(row) { choice.open(row.thing) }
        case .page, .nothing:
            line(row, opens: false)
        }
    }

    private func pressable(_ row: UsageListRow, action: @escaping () -> Void) -> some View {
        Button(action: action) { line(row, opens: true) }.buttonStyle(.press(.row))
    }

    private func line(_ row: UsageListRow, opens: Bool) -> some View {
        HStack(spacing: Space.blocks) {
            IconView(row.thing.icon, size: .size16).foregroundStyle(Palette.ink3)
            UsageName(row.thing.name, role: .settingName)
                .frame(maxWidth: .infinity, alignment: .leading)
            if read.showsMoney { number(row.cost, .settingName) }
            number(row.time, read.showsMoney ? .settingValue : .settingName)
            Chevron().opacity(opens ? 1 : 0)
        }
        .frame(minHeight: 46)
        .contentShape(Rectangle())
        .accessibilityElement(children: .combine)
    }

    private func number(_ words: AppWords, _ role: TextRole) -> some View {
        Phrase(words, role).monospacedDigit()
            .fixedSize()
            .frame(width: numberWidth, alignment: .trailing)
    }
}

/// The name of something counted: the app's words, or the service's text. A
/// chat's can be longer than its row has room for. It ends in "…" there, so
/// the numbers after it stay under their columns.
struct UsageName: View {
    let name: UsageThingName
    let role: TextRole

    init(_ name: UsageThingName, role: TextRole) {
        self.name = name
        self.role = role
    }

    var body: some View {
        Group {
            switch name {
            case .words(let words): Phrase(words, role)
            case .text(let text):
                MarkedTextView(
                    inRow: text, role: role, outsideLabel: ShellWords.fromOutside)
            }
        }
        .lineLimit(1)
    }
}

extension UsageKept {
    /// The icon of its kind.
    var icon: Icon {
        switch key.kind {
        case .chat, .comments, .deletedChats: .talk
        case .job, .jobs, .deletedJobs: .clock
        case .folder, .noFolder: .folder
        case .model: .model
        default: .other
        }
    }
}

/// The row that opens the limits, with how many are set.
private struct UsageLimitsLink: View {
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        let limits = usageLimitsState(
            loader.state(Calls.usageLimits, UsageLimitsParams()),
            models: loader.state(Calls.modelList, ModelListParams()), change: .yes)
        let set: AppWords? = if case .read(let read) = limits { read.set } else { nil }
        SettingsCard {
            SettingsLinkRow(SetUsageWords.limits, value: set) {
                context.navigation.open(.settings(.usageLimits))
            }
        }
        .holdingRead(Calls.usageLimits, UsageLimitsParams(), in: loader)
    }
}
