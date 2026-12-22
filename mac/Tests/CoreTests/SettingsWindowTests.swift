// The settings' state for one window: the "Add a rule" form stays as typed
// between pages, in its own window only, until the rule is added.

import Testing

@testable import Core

@MainActor @Test func theRuleFormStaysAsTypedWhenThePageIsOpenedAgain() {
    let window = Navigation()
    let settings = SettingsWindow.of(window)
    settings.addingRule = true
    settings.ruleForm.typed = "date"
    let again = SettingsWindow.of(window)
    #expect(again.addingRule)
    #expect(again.ruleForm.typed == "date")
    let other = SettingsWindow.of(Navigation())
    #expect(!other.addingRule)
    #expect(other.ruleForm.typed == "")
}

@MainActor @Test func anAddedRuleShutsTheFormAndEmptiesIt() {
    let settings = SettingsWindow.of(Navigation())
    settings.addingRule = true
    settings.ruleForm.typed = "date"
    settings.ruleAdded()
    #expect(!settings.addingRule)
    #expect(settings.ruleForm == SettingsRuleForm())
}
