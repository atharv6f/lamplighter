// What the pages of the area ask of an act: whether it is on its way, and
// whether how it ended says to read the page again.

import Core
import Design
import LinkRecords
import SwiftUI

extension View {
    /// Reads the page's reads again when one of its acts ends in a way that
    /// says to, so the owner sees what is true. A forgotten act draws no
    /// lines under its control, so the page watches its acts itself.
    func readingAgain(after states: [ActState?], read: @escaping @MainActor () -> Void)
        -> some View
    {
        onChange(of: states) { was, now in
            if skillsReadAgain(was: was, now: now) { read() }
        }
    }
}

extension View {
    /// Holds the list of skills while a page is on screen. A job's form offers
    /// them, and a message asks the list whether only models on this Mac may
    /// read the skill it takes along.
    func holdingSkills(in loader: ReadLoader) -> some View {
        holdingRead(Calls.skillList, SkillListParams(), in: loader)
    }
}

/// Whether a control's act is on its way, as its button draws it.
@MainActor func skillsButtonState<Params, Returns>(_ control: ActControl<Params, Returns>?)
    -> ActButtonState
{
    control?.state.isAtAnEnd == false ? .sending : .ready
}
