// The rows of the Activity page: Today's on a white sheet, and under them
// what can wait, folded to one line.

import Core
import Design
import Foundation
import LinkRecords
import SwiftUI
import Words

/// Rows that need the owner, the first five until the owner asks for more.
struct ActivityRowsView: View {
    let heading: AppWords
    let rows: [ActivityRow]
    let context: ScreenContext
    let answer: (ActivityRow) -> Void
    @State private var showsAll = false

    /// Five rows fit a window without scrolling.
    private static let first = 5

    var body: some View {
        let shown = showsAll ? rows : Array(rows.prefix(Self.first))
        VStack(alignment: .leading, spacing: Space.blocks) {
            Phrase(heading, .activityHead)
            VStack(alignment: .leading, spacing: 0) {
                ForEach(shown) { row in
                    ActivityRowView(row: row, context: context) { answer(row) }
                    if row.id != shown.last?.id {
                        Rectangle().fill(Palette.line).frame(height: 1)
                    }
                }
            }
            .rowsOnWhiteSheet()
            if shown.count < rows.count {
                TextLink(ActivityWords.showMore(rows.count - shown.count)) { showsAll = true }
            }
        }
    }
}

/// One row: what is asked, why, who asks, and what the owner can do.
private struct ActivityRowView: View {
    let row: ActivityRow
    let context: ScreenContext
    let answer: () -> Void
    /// "Later" shows while the pointer or the keyboard is on the row, so a
    /// list at rest has one button a row.
    @State private var pointed = false
    @FocusState private var focused: Bool

    var body: some View {
        HStack(alignment: .center, spacing: Space.inCard) {
            VStack(alignment: .leading, spacing: Space.inControl) {
                ActivityTitleView(title: row.title, role: .activityRowTitle)
                if let detail = row.detail {
                    ActivityDetailView(detail: detail).lineLimit(2)
                }
                ActivityFromView(row: row)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            if let acts = context.acts,
                activityCanWait(row, now: context.now(), zone: context.zone)
            {
                ActivityLaterButton(row: row, now: context.now, zone: context.zone, acts: acts)
                    .focused($focused)
                    .opacity(pointed || focused ? 1 : 0)
            }
            ActivityAnswerButton(row: row, kind: .line, height: .small, action: answer)
        }
        .padding(.vertical, Space.blocks)
        .contentShape(Rectangle())
        .onHover { pointed = $0 }
    }
}

/// Who a row is from and since when, on one line. A long name is cut, and
/// the time never is.
struct ActivityFromView: View {
    let row: ActivityRow

    var body: some View {
        HStack(spacing: 0) {
            JobsLineView(row.from, role: .activityFrom).lineLimit(1).truncationMode(.tail)
            if let since = row.since { Phrase(since, .activityFrom).fixedSize() }
        }
    }
}

/// A row's title, whoever wrote it.
struct ActivityTitleView: View {
    let title: ActivityRowTitle
    let role: TextRole

    var body: some View {
        switch title {
        case .question(let heading):
            QuestionHeadingView(heading: heading, role: role, inRow: true)
        case .line(let line): JobsLineView(line, role: role)
        case .marked(let text):
            MarkedTextView(inRow: text, role: role, outsideLabel: ShellWords.fromOutside)
        }
    }
}

/// The line under a row's title, whoever wrote it.
struct ActivityDetailView: View {
    let detail: ActivityRowDetail

    var body: some View {
        switch detail {
        case .line(let line): JobsLineView(line, role: .activityDetail)
        case .marked(let text):
            MarkedTextView(inRow: text, role: .activityDetail, outsideLabel: ShellWords.fromOutside)
        }
    }
}

/// The button that takes the owner to a row's answer.
struct ActivityAnswerButton: View {
    let row: ActivityRow
    let kind: ButtonKind
    let height: ButtonHeight
    let action: () -> Void

    var body: some View {
        switch row.answer {
        case .here(let words), .page(_, let words):
            Button(words.text, action: action).buttonStyle(.canvas(kind, height: height))
        }
    }
}

/// Puts a row off until tomorrow morning.
struct ActivityLaterButton: View {
    let row: ActivityRow
    let now: () -> Date
    let zone: DrawingZone
    @State private var putOff: ActControl<AttentionPutOffParams, AttentionPutOffReturns>

    init(row: ActivityRow, now: @escaping () -> Date, zone: DrawingZone, acts: ActRunner) {
        self.row = row
        self.now = now
        self.zone = zone
        _putOff = State(initialValue: acts.control(for: Calls.attentionPutOff))
    }

    var body: some View {
        ActivityQuietAct(words: ActivityWords.later, control: putOff) {
            AttentionPutOffParams(entry: row.id, until: activityLater(now: now(), zone: zone))
        }
    }
}

/// A quiet act beside a row's button. What went wrong is said in its place.
private struct ActivityQuietAct<Params: Codable & Sendable, Returns: Codable & Sendable>: View {
    let words: AppWords
    let control: ActControl<Params, Returns>
    let params: () -> Params

    var body: some View {
        VStack(alignment: .trailing, spacing: Space.inControl) {
            TextLink(words) { Task { await control.press(params()) } }
                .disabled(!control.state.isAtAnEnd)
            if let after = actAfter(
                control.state, canTryAgain: control.canTryAgain,
                proofNotPossible: control.proofNotPossible)
            {
                ActAfterLines(after, drawing: [.tryAgain]) { _ in
                    Task { await control.tryAgain() }
                }
            }
        }
        // Nothing is sent again from a row that has gone.
        .onDisappear { control.leave() }
    }
}

/// What can wait, folded to one line until the owner opens it.
struct ActivityCanWaitView: View {
    let groups: [ActivityFolderRows]
    let context: ScreenContext
    let answer: (ActivityRow) -> Void

    var body: some View {
        ActivityFold(
            title: ActivityWords.canWait, count: groups.map(\.rows.count).reduce(0, +),
            detail: ActivityWords.canWaitWhy, open: context.local["activity.canWait"] == .bool(true)
        ) {
            VStack(alignment: .leading, spacing: Space.blocks) {
                ForEach(Array(groups.enumerated()), id: \.offset) { _, group in
                    VStack(alignment: .leading, spacing: 0) {
                        if let heading = group.heading {
                            JobsLineView(heading, role: .activityFolder)
                        }
                        ForEach(group.rows) { row in
                            ActivitySmallRow(row: row, context: context) { answer(row) }
                        }
                    }
                }
            }
        }
    }
}

/// A row of what can wait: what it is, and a line of what the service said of
/// it, such as the fact to keep.
private struct ActivitySmallRow: View {
    let row: ActivityRow
    let context: ScreenContext
    let answer: () -> Void

    var body: some View {
        HStack(alignment: .center, spacing: Space.inCard) {
            VStack(alignment: .leading, spacing: 0) {
                ActivityTitleView(title: row.title, role: .activitySmallTitle)
                if case .marked = row.detail, let detail = row.detail {
                    ActivityDetailView(detail: detail)
                }
            }
            .lineLimit(1).truncationMode(.tail)
            .frame(maxWidth: .infinity, alignment: .leading)
            VStack(alignment: .leading, spacing: 0) {
                if let back = row.back {
                    JobsLineView(row.from, role: .activityFrom).lineLimit(1).truncationMode(.tail)
                    Phrase(back, .activityFrom)
                } else {
                    ActivityFromView(row: row)
                }
            }
            .frame(width: ActivityColumns.from, alignment: .leading)
            Group {
                if row.back != nil, let acts = context.acts {
                    ActivityBringBackButton(row: row, acts: acts)
                } else {
                    ActivityAnswerButton(row: row, kind: .line, height: .small, action: answer)
                }
            }
            .frame(width: ActivityColumns.answer, alignment: .trailing)
        }
        .padding(.vertical, Space.inControl)
    }
}

/// Brings back now a row that was put off.
private struct ActivityBringBackButton: View {
    let row: ActivityRow
    @State private var back: ActControl<AttentionBringBackParams, AttentionBringBackReturns>

    init(row: ActivityRow, acts: ActRunner) {
        self.row = row
        _back = State(initialValue: acts.control(for: Calls.attentionBringBack))
    }

    var body: some View {
        ActivityQuietAct(words: ActivityWords.bringBack, control: back) {
            AttentionBringBackParams(entry: row.id)
        }
    }
}

/// The widths the folded rows' parts stand in, in points.
enum ActivityColumns {
    /// Who a row is from.
    static let from: CGFloat = 230
    /// A row's button. One width, so the column before it starts at the same
    /// place on every row.
    static let answer: CGFloat = 88
}

/// A line that opens what it holds: its name, how many, and a word on them.
struct ActivityFold<Content: View>: View {
    let title: AppWords
    let count: Int?
    let detail: AppWords
    @State private var isOpen: Bool
    private let content: () -> Content

    init(
        title: AppWords, count: Int?, detail: AppWords, open: Bool,
        @ViewBuilder content: @escaping () -> Content
    ) {
        self.title = title
        self.count = count
        self.detail = detail
        _isOpen = State(initialValue: open)
        self.content = content
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            Button {
                isOpen.toggle()
            } label: {
                HStack(alignment: .firstTextBaseline, spacing: Space.related) {
                    Phrase(title, .activitySmallTitle)
                    if let count { Phrase(countWords(count), .activityFrom) }
                    Phrase(detail, .activityFrom)
                        .frame(maxWidth: .infinity, alignment: .trailing)
                    IconView(.down, size: .size13).foregroundStyle(Palette.ink3)
                        .rotationEffect(.degrees(isOpen ? 180 : 0))
                }
                .padding(.vertical, Space.blocks)
                .contentShape(Rectangle())
            }
            .buttonStyle(.press(.row))
            if isOpen { content().padding(.bottom, Space.blocks) }
        }
    }
}
