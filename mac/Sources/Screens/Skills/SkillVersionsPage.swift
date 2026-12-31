// The texts a skill has had, newest first, each with who wrote it, and what
// changed and in which chat when it was asked for in one. An earlier one
// opens to the lines that going back to it would change, with the press that
// puts it back.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page of a skill's texts.
struct SkillVersionsPage: View {
    let skill: SkillShown
    let goBack: ActControl<SkillGoBackParams, SkillGoBackReturns>?
    let context: ScreenContext
    let close: () -> Void
    /// The version whose lines are shown.
    @State private var opened: Rev?

    init(
        skill: SkillShown, goBack: ActControl<SkillGoBackParams, SkillGoBackReturns>?,
        context: ScreenContext, opened: Rev?, close: @escaping () -> Void
    ) {
        self.skill = skill
        self.goBack = goBack
        self.context = context
        self.close = close
        _opened = State(initialValue: opened)
    }

    var body: some View {
        PlacePage(
            SkillsWords.itsVersions,
            back: {
                // The way back names the skill, whose words are a record's.
                Button(action: close) {
                    HStack(spacing: Space.related) {
                        IconView(.back, size: .size14).foregroundStyle(Palette.ink3)
                        RecordTextView(skill.name, role: .back)
                    }
                }
                .buttonStyle(.press(.link))
            },
            lead: { Phrase(SkillsWords.versionsOfOneLead, .lead) }
        ) {
            VStack(alignment: .leading, spacing: Space.blocks) {
                ForEach(
                    skillVersionRows(
                        skill, sessions: context.source.store.sessions, zone: context.zone)
                ) { version in
                    row(version)
                }
            }
        }
        // Back on the skill, as it now reads.
        .onChange(of: goBack?.state == .done) { _, isDone in if isDone { close() } }
    }

    private func row(_ version: SkillVersionRow) -> some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            if let earlier = version.earlier {
                Button(action: { opened = opened == version.id ? nil : version.id }) {
                    HStack(spacing: Space.related) {
                        head(version)
                        Spacer(minLength: 0)
                        IconView(opened == version.id ? .down : .chev, size: .size14)
                            .foregroundStyle(Palette.ink3)
                    }
                    .contentShape(Rectangle())
                }
                .buttonStyle(.press(.row))
                whatChanged(version)
                if opened == version.id { changes(earlier) }
            } else {
                HStack(spacing: Space.related) {
                    head(version)
                    Spacer(minLength: 0)
                    Phrase(SkillsWords.inUseNow, .note)
                }
                whatChanged(version)
            }
        }
        .onWhiteSheet(padding: Space.cards)
    }

    @ViewBuilder private func head(_ version: SkillVersionRow) -> some View {
        if let when = version.when { Phrase(when, .itemTitle) }
        Phrase(SkillsWords.by, .note)
        ShownValueView(SkillsWords.writtenBy.shown(version.author), role: .note)
    }

    @ViewBuilder private func whatChanged(_ version: SkillVersionRow) -> some View {
        ForEach(Array(version.changed.enumerated()), id: \.offset) { _, line in
            MarkedTextView(line, role: .itemDetail, outsideLabel: ShellWords.fromOutside)
        }
        if let chat = version.chat {
            HStack(spacing: Space.related) {
                Phrase(SkillsWords.askedIn, .note)
                Button(action: { context.navigation.open(chat.opens) }) {
                    ChatsInOrderChatName(name: chat.name, role: .note)
                }
                .buttonStyle(.press(.link))
            }
        }
    }

    @ViewBuilder private func changes(_ version: SkillVersion) -> some View {
        CodeBox {
            ForEach(
                Array(skillVersionLines(version, inUse: skill.text).enumerated()), id: \.offset
            ) { _, line in
                SkillsChangeLine(line: line)
            }
        }
        ActButton(SkillsWords.goBackToThis, kind: .line, state: skillsButtonState(goBack)) {
            press(version)
        }
        .off(goBack == nil ? ActWords.notRunning : nil)
        if let goBack {
            PageActAfter(control: goBack, zone: context.zone, pressAgain: nil)
        }
    }

    private func press(_ version: SkillVersion) {
        Task { await goBack?.press(SkillGoBackParams(name: skill.id, to: version.skillRev)) }
    }
}
