// What every set-up screen shares, as the canvas draws it: a quiet trail of
// where the owner is, the unlit lamp, a heading and a lead, then what to
// choose, in one column in the middle of the window. There is no side menu
// yet. Opened again from the settings, the set-up also has a way back over
// the trail, which Escape presses too. Also the choice card the updates and
// the models screens draw.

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
        GeometryReader { room in
            ScrollView {
                VStack(alignment: .leading, spacing: Space.parts) {
                    if let flow, flow.canLeave {
                        BackLink(SetUpWords.backToSettings) { flow.leave() }
                            .keyboardShortcut(.cancelAction)
                    }
                    SetUpTrailView(at: SetUpTrail.at(page))
                    VStack(alignment: .leading, spacing: Space.inCard) {
                        // The lamp is unlit until set-up is done. The heading
                        // says where the owner is, so VoiceOver skips it.
                        Dot(.unknown, size: .size12).accessibilityHidden(true)
                        Phrase(heading, .setUpHeading)
                        if let lead { Phrase(lead, .lead) }
                    }
                    content
                }
                .frame(maxWidth: 640, alignment: .leading)
                .padding(.vertical, Space.page)
                .padding(.horizontal, Space.parts)
                .frame(maxWidth: .infinity, minHeight: room.size.height)
            }
            .scrollBounceBehavior(.basedOnSize)
        }
        .background(Palette.bg)
    }
}

/// The trail's five words, the one the owner is at in ink.
private struct SetUpTrailView: View {
    let at: Int

    var body: some View {
        HStack(spacing: Space.inCard) {
            ForEach(SetUpTrail.words.indices, id: \.self) { index in
                Phrase(SetUpTrail.words[index], index == at ? .trailHere : .trailOther)
            }
        }
        .accessibilityElement(children: .combine)
    }
}

/// One choice of a few, drawn as the canvas's card with a round mark: a
/// ring of ink around the chosen one. A choice that cannot be made is drawn
/// dimmed, with the reason under it.
struct SetUpChoice: View {
    let title: AppWords
    let detail: AppWords
    let chosen: Bool
    let choose: (() -> Void)?

    var body: some View {
        Button(action: { choose?() }) {
            HStack(alignment: .top, spacing: Space.inCard) {
                Circle()
                    .strokeBorder(chosen ? Palette.ink : Palette.soft, lineWidth: chosen ? 5 : 1.5)
                    .frame(width: 18, height: 18)
                    .padding(.top, Space.inControl)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: Space.inControl) {
                    Phrase(title, .itemTitle)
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
        .buttonStyle(.press(.card(radius: Radius.card)))
        .disabled(choose == nil)
        .accessibilityAddTraits(chosen ? .isSelected : [])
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
    /// The line under a choice's title.
    static let choiceDetail = TextRole(.small, Palette.ink3)
}
