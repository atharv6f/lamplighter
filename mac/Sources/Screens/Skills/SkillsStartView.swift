// The start "New skill", drawn in the home page's centre while it is chosen:
// its title and the line under it, the composer whose first message starts
// the chat, the card and the lines after the start, and the links to write
// the skill by hand or to start a plain chat.

import Core
import Design
import SwiftUI

/// The start "New skill", while the home page has it chosen.
struct SkillsStartPart: View {
    let context: ScreenContext
    @Environment(\.homeStartState) private var home

    var body: some View {
        if let home, home.chosen == SkillsStart.name {
            SkillsStartCentre(home: home, context: context)
        }
    }
}

/// The centre of the start.
private struct SkillsStartCentre: View {
    @Bindable var home: HomeStart
    let context: ScreenContext

    var body: some View {
        VStack(spacing: Space.parts) {
            Greeting(SkillsWords.newSkillTitle, lamp: context.lamp.light.dot) {
                Phrase(SkillsWords.newSkillLead, .lead)
                    .multilineTextAlignment(.center)
                    .frame(maxWidth: 520)
            }
            VStack(alignment: .leading, spacing: Space.inCard) {
                Composer(
                    SkillsWords.message, prompt: SkillsWords.newSkillPrompt, text: $home.draft,
                    onReturn: send,
                    controls: { EmptyView() },
                    send: {
                        SendButton(.send, SkillsWords.send, tip: ActWords.sendTip, action: send)
                            .disabled(
                                !home.hasMessage || skillsButtonState(home.control) == .sending)
                    }
                )
                // Drawn for the reader too, off, so the page keeps its shape.
                .disabled(home.control == nil)
                if let control = home.control {
                    SkillsActAfter(
                        control: control, zone: context.zone, confirm: { await home.confirm() },
                        tryAgain: { await home.tryAgain() }
                    ) { send() }
                }
            }
            HStack(spacing: Space.cards) {
                if context.opens(.newSkill) {
                    TextLink(SkillsWords.writeItYourself) { context.navigation.open(.newSkill) }
                }
                TextLink(SkillsWords.plainChat) { home.choose(nil) }
            }
        }
    }

    private func send() {
        Task { await home.send() }
    }
}
