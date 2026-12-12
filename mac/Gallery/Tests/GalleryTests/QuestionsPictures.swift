// Pictures of the questions, modes and code area's own parts, each drawn
// alone: the list of permission modes, as "ChatMode" and "ChatModeOutside"
// draw it, and the chip that opens it. Every word is the canvas's or made up.

import Core
import Design
import SwiftUI
import Testing

@testable import Screens

@Test @MainActor func questionsTheListOfModes() {
    let view = whitePage {
        QuestionsModeList(
            menu: questionsModeMenu(inUse: .auto, readOutside: false), pick: { _ in },
            close: {}, openPermissions: {})
        QuestionsModeList(
            menu: questionsModeMenu(inUse: .ask, readOutside: true), pick: { _ in }, close: {},
            openPermissions: nil)
        HStack(spacing: 14) {
            QuestionsModeControl(
                menu: questionsModeMenu(inUse: .readOnly, readOutside: false),
                isOpen: .constant(false), pick: { _ in }, openPermissions: nil)
            QuestionsModeControl(
                menu: questionsModeMenu(inUse: .init(rawValue: "made_up_mode"), readOutside: false),
                isOpen: .constant(false), pick: { _ in }, openPermissions: nil)
        }
    }
    expectPicture(of: view, width: 480, named: "Modes", in: "questions")
}
