// The round arrow at the head of a sheet or a page whose rows a job's run
// looked up, and the line under the head after it is pressed.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The round arrow. It is there only when there is something to look up again.
struct UpdateNowButton: View {
    let updating: UpdateNow
    let context: ScreenContext

    init(_ updating: UpdateNow, _ context: ScreenContext) {
        self.updating = updating
        self.context = context
    }

    var body: some View {
        ZStack {
            // It holds the read also while there is no arrow to show.
            Color.clear.frame(width: 0, height: 0)
            if let tip = updating.tip(now: context.now(), in: context.zone) {
                IconButton(.tryAgain, UpdateNowWords.updateNow, tip: tip) {
                    Task { await updating.press() }
                }
                .disabled(!updating.canPress)
            }
        }
        .holdingRead(Calls.artifactLookUp, updating.read, in: context.source.loader)
    }
}

/// What came of pressing the arrow. Nothing is drawn before it is pressed.
struct UpdateNowAfter: View {
    let line: AppWords?
    let control: UpdateNowControl
    let zone: DrawingZone

    var body: some View {
        if line != nil || !isQuiet {
            VStack(alignment: .leading, spacing: Space.related) {
                if let line { Phrase(line, .chatDetailText) }
                PageActAfter(control: control, zone: zone, pressAgain: nil)
                if control.state == .ended(.notSent) {
                    Phrase(ActWords.notRunning, .chatDetailText)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.vertical, Space.related)
            .padding(.leading, Space.parts)
            .padding(.trailing, Space.cards)
            .overlay(alignment: .bottom) { Rectangle().fill(Palette.line).frame(height: 1) }
        }
    }

    /// Whether the act has nothing to say.
    private var isQuiet: Bool { control.state == .ready || control.state == .ended(.forgotten) }
}
