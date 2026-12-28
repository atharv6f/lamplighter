// Pictures of the controls, the switch and the dots: every kind of dot, the
// buttons in every kind at both heights and switched off, the switch both
// ways on both grounds, the small controls that choose, a row that opens a
// page, and the two fields. Every word is made up.

import Design
import SwiftUI
import Testing

@Test @MainActor func theDots() {
    let view = whitePage {
        HStack(spacing: 24) {
            ForEach(DotKind.allCases, id: \.self) { kind in
                Dot(kind, size: .size10)
            }
        }
        .padding(8)
        HStack(spacing: 24) {
            ForEach(DotSize.allCases, id: \.self) { size in
                Dot(.lamp, size: size)
            }
        }
        .padding(8)
        HStack(spacing: 24) {
            Outcome(.pass, "Passed")
            Outcome(.light, "Passed a lighter check")
            Outcome(.fail, "Failed")
            Outcome(.unknown, "Not checked")
        }
    }
    expectPicture(of: view, named: "Dots", in: "blocks")
}

@Test @MainActor func theButtons() {
    let view = whitePage {
        HStack(spacing: 12) {
            Button("Send") {}.buttonStyle(.canvas(.ink))
            Button("Not now") {}.buttonStyle(.canvas(.line))
            Button("Cancel") {}.buttonStyle(.canvas(.soft))
            Button("Send") {}.buttonStyle(.canvas(.ink)).disabled(true)
        }
        HStack(spacing: 12) {
            Button("Run it now") {}.buttonStyle(.canvas(.ink, height: .small))
            Button("Edit") {}.buttonStyle(.canvas(.line, height: .small))
        }
        HStack(spacing: 12) {
            Button("Allow") {}.buttonStyle(.canvas(.nightInk))
            Button("Not now") {}.buttonStyle(.canvas(.night))
        }
        .padding(16)
        .background(Palette.night)
    }
    expectPicture(of: view, named: "Buttons", in: "blocks")
}

@Test @MainActor func theSwitches() {
    let view = whitePage {
        HStack(spacing: 16) {
            Toggle("Notify me", isOn: .constant(true)).toggleStyle(.canvasSwitch)
            Toggle("Notify me", isOn: .constant(false)).toggleStyle(.canvasSwitch)
        }
        HStack(spacing: 16) {
            Toggle("Private", isOn: .constant(true)).toggleStyle(.canvasSwitchOnNight)
            Toggle("Private", isOn: .constant(false)).toggleStyle(.canvasSwitchOnNight)
        }
        .padding(16)
        .background(Palette.night)
    }
    expectPicture(of: view, named: "Switches", in: "blocks")
}

@Test @MainActor func theChoices() {
    let view = whitePage {
        HStack(spacing: 12) {
            Button("Every day") {}.buttonStyle(.pick)
            Button("site-tools") {}.buttonStyle(.chip)
            Button("invoice-names") {}.buttonStyle(.fixedChip)
            Button("Set up a job") {}.buttonStyle(.pill)
        }
        GoRow("Models", detail: "Which model does the work, and what it may spend.") {}
        HStack(spacing: 12) {
            Phrase("A settings row that opens a page ends in", .note)
            Chevron()
        }
    }
    expectPicture(of: view, named: "Choices", in: "blocks")
}

@Test @MainActor func theFields() {
    let view = whitePage {
        TextField("Name", text: .constant("Trips")).fieldLook()
        TextField("Branch", text: .constant("lamplighter/7c2e")).monoFieldLook()
        TextField("Folder", text: .constant("")).fieldLook()
        TextField(text: .constant(""), prompt: Text(verbatim: "")) { Text(verbatim: "Search") }
            .fieldLook()
            .emptyWords("Search what Lamplighter remembers", isEmpty: true)
        TextEditor(text: .constant("Each morning, file the invoices under their year."))
            .textAreaLook()
    }
    expectPicture(of: view, named: "Fields", in: "blocks")
}
