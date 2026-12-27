// The texts a skill had before, newest first. One opens to the lines that
// going back to it would change, with the press that puts it back.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page of a skill's earlier texts.
struct SkillVersionsPage: View {
    let skill: SkillShown
    let goBack: ActControl<SkillGoBackParams, SkillGoBackReturns>?
    let zone: DrawingZone
    let close: () -> Void
    /// The version whose lines are shown.
    @State private var opened: Rev?

    init(
        skill: SkillShown, goBack: ActControl<SkillGoBackParams, SkillGoBackReturns>?,
        zone: DrawingZone, opened: Rev?, close: @escaping () -> Void
    ) {
        self.skill = skill
        self.goBack = goBack
        self.zone = zone
        self.close = close
        _opened = State(initialValue: opened)
    }

    var body: some View {
        PlacePage(
            SkillsWords.earlierVersions,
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
                ForEach(skill.versions, id: \.skillRev) { version in
                    row(version)
                }
            }
        }
        // Back on the skill, as it now reads.
        .onChange(of: goBack?.state == .done) { _, isDone in if isDone { close() } }
    }

    private func row(_ version: SkillVersion) -> some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            Button(action: { opened = opened == version.skillRev ? nil : version.skillRev }) {
                HStack(spacing: Space.related) {
                    Phrase(skillVersionTime(version, zone: zone), .itemTitle)
                    Phrase(SkillsWords.by, .note)
                    ShownValueView(SkillsWords.writtenBy.shown(version.author), role: .note)
                    Spacer(minLength: 0)
                    IconView(opened == version.skillRev ? .down : .chev, size: .size14)
                        .foregroundStyle(Palette.ink3)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.press(.row))
            if opened == version.skillRev { changes(version) }
        }
        .onWhiteSheet(padding: Space.cards)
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
            PageActAfter(control: goBack, zone: zone, pressAgain: nil)
        }
    }

    private func press(_ version: SkillVersion) {
        Task { await goBack?.press(SkillGoBackParams(name: skill.id, to: version.skillRev)) }
    }
}
