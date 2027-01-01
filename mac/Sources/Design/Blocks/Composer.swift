// The box the owner types a message in: the field on top, and under it the
// chat's mode, any chips, any switch, and the round button that sends or
// stops. The screen hands in the controls under the field, since which ones
// show depends on the place. Turning the whole box off with `.disabled` greys
// the round button, as the canvas does when the service is not running.
// Return in the field does what the round button does.

import SwiftUI
import Words

/// The box the owner types a message in.
public struct Composer<Added: View, Note: View, Controls: View, Send: View>: View {
    let name: AppWords
    let prompt: AppWords
    @Binding var text: String
    let onReturn: () -> Void
    let added: Added
    let note: Note
    let controls: Controls
    let send: Send
    @Environment(\.ground) private var ground

    /// The box: `name` is what VoiceOver calls the field, `prompt` the words
    /// shown in it while it is empty, `text` the draft, and `onReturn` what
    /// Return in the field does, which is what the round button does.
    /// `added` sits over the field: what goes with the message, such as its
    /// images. `note` sits under it: what the owner must know before sending.
    public init(
        _ name: AppWords, prompt: AppWords, text: Binding<String>,
        onReturn: @escaping () -> Void, @ViewBuilder added: () -> Added,
        @ViewBuilder note: () -> Note, @ViewBuilder controls: () -> Controls,
        @ViewBuilder send: () -> Send
    ) {
        self.name = name
        self.prompt = prompt
        self._text = text
        self.onReturn = onReturn
        self.added = added()
        self.note = note()
        self.controls = controls()
        self.send = send()
    }

    /// The field, then the row of controls with the round button at its end.
    public var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            added
            field
            note
            HStack(spacing: Space.inCard) {
                FlowRow(spacing: Space.inCard) { controls }
                Spacer(minLength: 0)
                send
            }
            .frame(minHeight: 34)
        }
        .padding(.top, Space.inCard)
        .padding(.trailing, Space.blocks)
        .padding(.bottom, Space.blocks)
        .padding(.leading, Space.inCard)
        .background(
            RoundedRectangle(cornerRadius: Radius.large)
                .fill(ground == .night ? Palette.night2 : Palette.sheet)
                .dropShadow(.card)
        )
        .overlay(
            RoundedRectangle(cornerRadius: Radius.large)
                .strokeBorder(ground == .night ? Palette.nline : Palette.line)
        )
    }

    /// The field, with the prompt drawn under it while the draft is empty.
    private var field: some View {
        ComposerField(
            name: name, text: $text, colour: ground == .night ? Palette.ntext : Palette.ink,
            onReturn: onReturn
        )
        .background(alignment: .topLeading) {
            if text.isEmpty {
                Text(verbatim: prompt.text)
                    .textStyle(ComposerField.style)
                    // Where the first word typed will stand.
                    .level(ComposerField.style, with: ComposerField.style)
                    .foregroundStyle(ground == .night ? Palette.ntext2 : Palette.ink3)
                    .lineLimit(1)
                    .accessibilityHidden(true)
            }
        }
        .padding(.vertical, Space.inControl)
        .padding(.horizontal, Space.inControl)
    }
}

extension Composer where Added == EmptyView, Note == EmptyView {
    /// A box with nothing but its field and its controls.
    public init(
        _ name: AppWords, prompt: AppWords, text: Binding<String>,
        onReturn: @escaping () -> Void, @ViewBuilder controls: () -> Controls,
        @ViewBuilder send: () -> Send
    ) {
        self.init(
            name, prompt: prompt, text: text, onReturn: onReturn, added: { EmptyView() },
            note: { EmptyView() }, controls: controls, send: send)
    }
}

/// The box a message is changed in, where it stands in the talk and on the
/// ground of the message itself: what goes with it, the field, what the owner
/// must know, and a last line with their choice at the left and the buttons at
/// the right. Return in the field does what the last button does.
public struct MessageBox<Added: View, Note: View, Choice: View, Buttons: View>: View {
    let name: AppWords
    @Binding var text: String
    let onReturn: () -> Void
    let added: Added
    let note: Note
    let choice: Choice
    let buttons: Buttons
    @Environment(\.ground) private var ground

    /// The box: `name` is what VoiceOver calls the field, and `text` the
    /// message in it.
    public init(
        _ name: AppWords, text: Binding<String>, onReturn: @escaping () -> Void,
        @ViewBuilder added: () -> Added, @ViewBuilder note: () -> Note,
        @ViewBuilder choice: () -> Choice, @ViewBuilder buttons: () -> Buttons
    ) {
        self.name = name
        self._text = text
        self.onReturn = onReturn
        self.added = added()
        self.note = note()
        self.choice = choice()
        self.buttons = buttons()
    }

    /// The parts, one under another.
    public var body: some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            added
            ComposerField(
                name: name, text: $text, colour: ground == .night ? Palette.ntext : Palette.ink,
                onReturn: onReturn)
            note
            HStack(spacing: Space.related) {
                choice
                Spacer(minLength: 0)
                buttons
            }
        }
        .padding(Space.inCard)
        .background(
            RoundedRectangle(cornerRadius: Radius.large)
                .fill(ground == .night ? Palette.night2 : Palette.bubble)
        )
    }
}

/// What the round button at the end of the composer does.
public enum SendKind: Sendable {
    /// Sends the message: an arrow up.
    case send
    /// Stops the work going on: a small square.
    case stop
}

/// The round button at the end of the composer. Its words are for VoiceOver
/// only, as the canvas draws a mark in their place; its tip says what a
/// press does, for a pointer that rests on it.
public struct SendButton: View {
    let kind: SendKind
    let words: AppWords
    let tip: AppWords
    let action: () -> Void
    @Environment(\.ground) private var ground
    @Environment(\.isEnabled) private var isEnabled

    /// The button of a kind, named by `words`, with its tooltip.
    public init(
        _ kind: SendKind, _ words: AppWords, tip: AppWords, action: @escaping () -> Void
    ) {
        self.kind = kind
        self.words = words
        self.tip = tip
        self.action = action
    }

    /// The round button.
    public var body: some View {
        Button(action: action) {
            // The size and the shape belong to the label: a frame around the
            // button would leave only the small mark to take a press.
            mark.frame(width: 34, height: 34).contentShape(Circle())
        }
        .buttonStyle(.press(.mark(radius: 17)))
        .background(Circle().fill(roundColour))
        .accessibilityLabel(Text(verbatim: words.text))
        .help(Text(verbatim: tip.text))
    }

    @ViewBuilder private var mark: some View {
        switch kind {
        case .send:
            IconView(.send, size: .size16)
                .foregroundStyle(ground == .night ? Palette.night : Palette.onStrong)
        case .stop:
            IconView(.stop, size: .size14).foregroundStyle(Palette.onStrong)
        }
    }

    /// The canvas draws stop in ink on both grounds, and an off send in the
    /// soft line colour of its ground.
    private var roundColour: Color {
        switch (kind, ground, isEnabled) {
        case (.stop, _, _): Palette.ink
        case (.send, .day, true): Palette.ink
        case (.send, .night, true): Palette.ntext
        case (.send, .day, false): Palette.soft
        case (.send, .night, false): Palette.nline
        }
    }
}

/// The chat's permission mode under the composer's field: the mode's name
/// and a mark that a list opens.
public struct ModeControlStyle: ButtonStyle {
    @Environment(\.ground) private var ground

    /// The control.
    public func makeBody(configuration: Configuration) -> some View {
        let colour = ground == .night ? Palette.ntext2 : Palette.ink2
        return HStack(spacing: Space.related) {
            configuration.label
            IconView(.down, size: .size13)
        }
        .textStyle(.small)
        .lineLimit(1)
        .fixedSize()
        .foregroundStyle(colour)
        .padding(.vertical, Space.inControl)
        .padding(.leading, Space.related)
        .padding(.trailing, Space.related)
        .frame(minHeight: 30)
        .contentShape(RoundedRectangle(cornerRadius: Radius.small))
    }
}

extension ButtonStyle where Self == ModeControlStyle {
    /// The chat's permission mode under the composer's field.
    public static var modeControl: Self { ModeControlStyle() }
}
