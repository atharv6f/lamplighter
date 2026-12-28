// The calendar over the usage page: ready choices of days at the left, and
// two months where the first day pressed starts a range and the second ends
// it. Each press shows its days on the page at once. In a narrow window it is
// one month, under the ready choices.

import Core
import Design
import Foundation
import LinkRecords
import SwiftUI
import Words

/// The calendar.
struct UsageCalendarMenu: View {
    let read: SetUsageRead
    @Binding var choice: UsageChoice
    let loader: ReadLoader
    let close: () -> Void
    /// A day of the month at the right. Nil is the month the days shown end
    /// in.
    @State private var month: Date?
    /// The first day of a range, once it is pressed.
    @State private var start: Date?
    @Environment(\.roomForMenu) private var room

    private static let readyWidth: CGFloat = 148
    private static let narrowWidth: CGFloat = 272
    /// The whole menu with two months in it: what is in it, and the room
    /// round that.
    private static let wideWidth =
        readyWidth + Space.inCard + 2 * UsageMonthView.width + Space.cards
        + 2 * (Space.inControl + Space.related)

    var body: some View {
        let days = usageCalendarDays(ending: month ?? read.days.last, today: read.today)
        let params = choice.calendarRead(days)
        let calendar = usageCalendar(
            days, shown: read.days, today: read.today,
            used: loader.state(Calls.usageView, params).answered)
        PageMenu(width: .fitted, close: close) {
            Group {
                if room < Self.wideWidth { narrow(calendar) } else { wide(calendar) }
            }
            .fixedSize()
            .padding(Space.inControl)
        }
        .holdingRead(Calls.usageView, params, in: loader)
    }

    /// The ready choices beside two months.
    private func wide(_ calendar: UsageCalendar) -> some View {
        HStack(alignment: .top, spacing: Space.inCard) {
            VStack(alignment: .leading, spacing: Space.inControl) {
                ForEach(calendar.ready.indices, id: \.self) { ready(calendar.ready[$0]) }
            }
            .frame(width: Self.readyWidth)
            VStack(alignment: .leading, spacing: Space.blocks) {
                HStack(alignment: .top, spacing: Space.cards) {
                    ForEach(calendar.months.indices, id: \.self) { index in
                        UsageMonthView(
                            month: calendar.months[index],
                            earlier: index == 0 ? { month = calendar.earlier } : nil,
                            later: index == 1 ? later(calendar) : nil,
                            pickMonth: { show($0) }, pickDay: press)
                    }
                }
                HStack(spacing: Space.related) {
                    ends(calendar)
                    Spacer(minLength: 0)
                    total
                }
            }
        }
    }

    /// For a narrow page: the ready choices two to a line over the later
    /// month alone, which both arrows then move.
    private func narrow(_ calendar: UsageCalendar) -> some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            VStack(alignment: .leading, spacing: Space.inControl) {
                ForEach(Array(stride(from: 0, to: calendar.ready.count, by: 2)), id: \.self) {
                    line in
                    HStack(spacing: Space.inControl) {
                        ready(calendar.ready[line])
                        if line + 1 < calendar.ready.count {
                            ready(calendar.ready[line + 1])
                        } else {
                            Color.clear.frame(maxWidth: .infinity, maxHeight: 1)
                        }
                    }
                }
            }
            UsageMonthView(
                month: calendar.months[1], earlier: { month = calendar.earlier },
                later: later(calendar), pickMonth: { show($0) }, pickDay: press
            )
            .frame(maxWidth: .infinity)
            HStack(spacing: Space.related) { ends(calendar) }
            HStack(spacing: Space.related) { total }
        }
        .frame(width: Self.narrowWidth)
    }

    private func ready(_ ready: UsageReadyDays) -> some View {
        MenuEntry(ready.name, mark: ready.isOn ? .chosen : .none) {
            show(ready.days)
            close()
        }
    }

    private func later(_ calendar: UsageCalendar) -> (() -> Void)? {
        calendar.later.map { later in { month = later } }
    }

    /// The first and the last of the days shown.
    @ViewBuilder private func ends(_ calendar: UsageCalendar) -> some View {
        end(calendar.from)
        Phrase(SetUsageWords.to, .usageAmount)
        end(calendar.to)
    }

    @ViewBuilder private var total: some View {
        Phrase(read.total, .usageRow)
        Phrase(read.totalNote, .usageAmount)
    }

    private func end(_ words: AppWords) -> some View {
        Phrase(words, .usageRow)
            .padding(.horizontal, Space.related)
            .padding(.vertical, Space.inControl)
            .overlay(RoundedRectangle(cornerRadius: Radius.small).strokeBorder(Palette.line))
    }

    private func show(_ days: UsageDays) {
        start = nil
        choice.show(days, today: read.today)
    }

    private func press(_ day: Date) {
        // The months stay where they are while a range is picked in them.
        month = month ?? read.days.last
        if let from = start {
            show(UsageDays(from, day))
        } else {
            show(UsageDays(day, day))
            start = day
        }
    }
}

/// One month of the calendar, with an arrow at its outer side.
private struct UsageMonthView: View {
    let month: UsageMonth
    let earlier: (() -> Void)?
    let later: (() -> Void)?
    let pickMonth: (UsageDays) -> Void
    let pickDay: (Date) -> Void
    private static let side: CGFloat = 32
    static let width = side * 7

    var body: some View {
        VStack(spacing: Space.inControl) {
            HStack(spacing: 0) {
                arrow(.back, SetUsageWords.monthBefore, earlier)
                Button {
                    month.whole.map(pickMonth)
                } label: {
                    Phrase(month.name, .itemTitle).frame(maxWidth: .infinity, minHeight: 30)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.press(.mark(radius: Radius.small)))
                .disabled(month.whole == nil)
                arrow(.chev, SetUsageWords.monthAfter, later)
            }
            Grid(horizontalSpacing: 0, verticalSpacing: 0) {
                GridRow {
                    ForEach(SetUsageWords.weekdays.indices, id: \.self) { index in
                        Phrase(SetUsageWords.weekdays[index], .itemDetail)
                    }
                }
                .accessibilityHidden(true)
                ForEach(month.weeks.indices, id: \.self) { week in
                    GridRow {
                        ForEach(month.weeks[week].indices, id: \.self) { place in
                            if let day = month.weeks[week][place] {
                                cell(day)
                            } else {
                                Color.clear.frame(width: Self.side, height: Self.side)
                            }
                        }
                    }
                }
            }
        }
        .frame(width: Self.width)
    }

    @ViewBuilder private func arrow(
        _ icon: Icon, _ words: AppWords, _ action: (() -> Void)?
    ) -> some View {
        if let action {
            IconButton(icon, words, size: .small, action: action)
        } else {
            Color.clear.frame(width: 30, height: 1)
        }
    }

    private func cell(_ day: UsageMonthDay) -> some View {
        let isEnd = day.isFirst || day.isLast
        return Button {
            pickDay(day.day)
        } label: {
            VStack(spacing: Space.inControl) {
                Phrase(day.number, isEnd ? .usageDayEnd : .usageRow)
                Capsule().fill(isEnd ? Palette.onStrong : Palette.ink3)
                    .frame(width: day.share > 0 ? max(2, 18 * day.share) : 0, height: 3)
            }
            .frame(width: Self.side, height: Self.side + Space.inControl)
            .background {
                UnevenRoundedRectangle(
                    topLeadingRadius: day.isFirst ? Radius.small : 0,
                    bottomLeadingRadius: day.isFirst ? Radius.small : 0,
                    bottomTrailingRadius: day.isLast ? Radius.small : 0,
                    topTrailingRadius: day.isLast ? Radius.small : 0
                )
                .fill(isEnd ? Palette.teal : day.isShown ? Palette.hover : .clear)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.mark(radius: Radius.small)))
        .disabled(day.isToCome)
        .accessibilityLabel(Text(verbatim: day.said.text))
        .accessibilityAddTraits(day.isShown ? .isSelected : [])
    }
}

extension TextRole {
    /// The number of the first or the last day shown.
    fileprivate static let usageDayEnd = TextRole(.body, Palette.onStrong, oneLine: true)
}
