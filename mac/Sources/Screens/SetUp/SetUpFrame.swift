// What every set-up screen shares: the trail of steps at the top, showing
// those done, the one the owner is at and those to come, then a heading and
// a lead, then what to choose, in one column. The column starts at the top,
// so the trail stays in one place from screen to screen. There is no side
// menu yet. Opened again from the settings, the set-up also has a way back
// over the trail, which Escape presses too. Also the choice card the updates
// and the models screens draw.

import Core
import Design
import SwiftUI
import Words

/// One set-up screen's frame around what it asks.
struct SetUpFrame<Content: View>: View {
    let page: SetUpPage
    let flow: SetUpFlow?
    let heading: AppWords
    let lead: AppWords?
    let content: Content

    init(
        _ page: SetUpPage, flow: SetUpFlow?, heading: AppWords, lead: AppWords? = nil,
        @ViewBuilder content: () -> Content
    ) {
        self.page = page
        self.flow = flow
        self.heading = heading
        self.lead = lead
        self.content = content()
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Space.parts) {
                if let flow, flow.canLeave {
                    BackLink(SetUpWords.backToSettings) { flow.leave() }
                        .keyboardShortcut(.cancelAction)
                }
                SetUpTrailView(at: SetUpTrail.at(page))
                VStack(alignment: .leading, spacing: Space.inCard) {
                    Phrase(heading, .setUpHeading)
                    if let lead { Phrase(lead, .lead) }
                }
                content
            }
            .frame(maxWidth: 640, alignment: .leading)
            .padding(.vertical, Space.page)
            .padding(.horizontal, Space.parts)
            .frame(maxWidth: .infinity)
        }
        .scrollBounceBehavior(.basedOnSize)
        .background(Palette.bg)
    }
}

/// The trail's five steps, each with its mark: a tick once done, a ring of
/// ink where the owner is, a pale ring for those to come.
private struct SetUpTrailView: View {
    let at: Int

    var body: some View {
        HStack(spacing: Space.inCard) {
            ForEach(SetUpTrail.words.indices, id: \.self) { index in
                HStack(spacing: Space.related) {
                    TrailMark(done: index < at, here: index == at)
                    Phrase(SetUpTrail.words[index], index == at ? .trailHere : .trailOther)
                }
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(Text(verbatim: SetUpTrail.spoken(at: at).text))
    }
}

/// One step's mark on the trail.
private struct TrailMark: View {
    let done: Bool
    let here: Bool

    var body: some View {
        ZStack {
            if done {
                Circle().fill(Palette.ink)
                IconView(.check, size: .size12).foregroundStyle(Palette.white)
            } else {
                Circle().strokeBorder(here ? Palette.ink : Palette.soft, lineWidth: here ? 4 : 1.5)
            }
        }
        .frame(width: 16, height: 16)
    }
}

/// One choice of a few, drawn as the canvas's card with a round mark: a
/// ring of ink around the chosen one. A choice that cannot be made is no
/// button: its ring is dashed and its words stay dark enough to read, since
/// the reason under it is the line the owner needs.
struct SetUpChoice: View {
    let title: AppWords
    let detail: AppWords
    let chosen: Bool
    let choose: (() -> Void)?

    var body: some View {
        if let choose {
            Button(action: choose) { card }
                .buttonStyle(.press(.card(radius: Radius.card)))
                .accessibilityAddTraits(chosen ? .isSelected : [])
        } else {
            card.accessibilityElement(children: .combine)
        }
    }

    private var card: some View {
        HStack(alignment: .top, spacing: Space.inCard) {
            mark
                .frame(width: 18, height: 18)
                .padding(.top, Space.inControl)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Space.inControl) {
                Phrase(title, choose == nil ? .choiceShutTitle : .itemTitle)
                Phrase(detail, .choiceDetail)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(.vertical, Space.inCard)
        .padding(.horizontal, Space.inCard)
        .overlay(
            RoundedRectangle(cornerRadius: Radius.card)
                .strokeBorder(chosen ? Palette.ink : Palette.line, lineWidth: chosen ? 1.5 : 1)
        )
        .contentShape(Rectangle())
    }

    @ViewBuilder private var mark: some View {
        if choose == nil {
            Circle().strokeBorder(Palette.soft, style: StrokeStyle(lineWidth: 1.5, dash: [2, 2]))
        } else {
            Circle()
                .strokeBorder(chosen ? Palette.ink : Palette.soft, lineWidth: chosen ? 5 : 1.5)
        }
    }
}

extension TextRole {
    /// A set-up screen's heading, in the head typeface at the greeting's
    /// size.
    static let setUpHeading = TextRole(.greeting, Palette.ink, heading: true)
    /// The trail's word for the screen the owner is at.
    static let trailHere = TextRole(.small.semibold, Palette.ink)
    /// The trail's other words.
    static let trailOther = TextRole(.small, Palette.ink3)
    /// The title of a choice that cannot be made.
    static let choiceShutTitle = TextRole(.body.semibold, Palette.ink3)
    /// The line under a choice's title.
    static let choiceDetail = TextRole(.small, Palette.ink3)
}
