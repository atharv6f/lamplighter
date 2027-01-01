// A card that asks the owner something other than an approval: what is asked,
// what it is about, why, and the controls.
// Every part but the frame is a view the screen hands in, since a question's
// words come from the service as records.

import SwiftUI
import Words

/// An open question, in its card.
public struct AskCard<Title: View, Exact: View, Why: View, Actions: View>: View {
    let label: AppWords?
    let title: Title
    let exact: Exact
    let why: Why
    let actions: Actions

    /// The card, each part handed in. The label stands over the title of a card
    /// the owner did not ask for, in place of its dot.
    public init(
        _ label: AppWords? = nil,
        @ViewBuilder title: () -> Title,
        @ViewBuilder exact: () -> Exact,
        @ViewBuilder why: () -> Why,
        @ViewBuilder actions: () -> Actions
    ) {
        self.label = label
        self.title = title()
        self.exact = exact()
        self.why = why()
        self.actions = actions()
    }

    /// The card.
    public var body: some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            if let label {
                VStack(alignment: .leading, spacing: Space.inControl) {
                    Phrase(label, .needsYou)
                    title.role(.askTitle)
                }
            } else {
                HStack(spacing: Space.blocks) {
                    Dot(.needs, size: .size9)
                    title.role(.askTitle)
                }
            }
            exact
            why.role(.askWhy)
            actions
        }
        .askCardFace()
    }
}

extension View {
    /// The sheet of a card that asks the owner something, as wide as its place. A
    /// card with parts of its own, such as a list of answers, stands on it too.
    public func askCardFace() -> some View {
        padding(Space.cards)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: Radius.card).fill(Palette.sheet))
            .overlay(RoundedRectangle(cornerRadius: Radius.card).strokeBorder(Palette.line))
            .dropShadow(.card)
    }
}

/// A question that has ended: one line with the action and how it ended.
public struct AskedLine<Title: View, How: View>: View {
    let title: Title
    let how: How
    @Environment(\.ground) private var ground

    /// The line.
    public init(@ViewBuilder title: () -> Title, @ViewBuilder how: () -> How) {
        self.title = title()
        self.how = how()
    }

    /// A quiet dot beside the action, then how it ended. A long action
    /// wraps beside the dot, which stays on its first line.
    public var body: some View {
        HStack(alignment: .top, spacing: Space.blocks) {
            // The dot's frame is one line high, so it sits on the first line.
            Dot(.idle, size: .size7).frame(height: TextStyle.body.lineHeight)
            FlowRow(spacing: Space.blocks) {
                title
                    .textStyle(.body.semibold)
                    .foregroundStyle(ground == .night ? Palette.ntext2 : Palette.ink2)
                how
                    .textStyle(.body)
                    .foregroundStyle(ground == .night ? Palette.ntext2 : Palette.ink3)
            }
        }
    }
}
