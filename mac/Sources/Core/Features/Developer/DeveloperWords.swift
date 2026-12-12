// The developer's place area's own words: the canvas's words for its pages,
// and the app's own words for what the canvas does not draw.

import Words

/// The developer's place area's words.
public enum DeveloperWords {
    /// The Developer page.
    public enum Page {
        /// The page's title.
        public static let title: AppWords = "Developer"
        /// The line under the title.
        public static let lead: AppWords =
            "For people who want to see the machinery. Nothing here is needed to get work done."
        /// The heading of the rows about one run.
        public static let lookIntoARun: AppWords = "Look into a run"
        /// The traces row's name.
        public static let traces: AppWords = "Traces"
        /// The line under the traces row's name.
        public static let tracesDetail: AppWords =
            "Every run, step, model call and tool call, with tokens, cost and time. In Phoenix,"
            + " on this Mac."
        /// The button that opens the trace viewer.
        public static let openPhoenix: AppWords = "Open Phoenix"
        /// The row that opens what the model was sent.
        public static let sent: AppWords = "What the model was sent"
        /// The line under that row's name.
        public static let sentDetail: AppWords =
            "The exact text of one request, and what was cut from it. A step's call and result"
            + " are in every chat's Details"
        /// The row that compares two runs.
        public static let compare: AppWords = "Compare two runs"
        /// The line under that row's name.
        public static let compareDetail: AppWords = "The first step where they differ"
        /// The row that runs again from a step.
        public static let rerun: AppWords = "Run again from a step"
        /// The line under that row's name.
        public static let rerunDetail: AppWords =
            "Ask the model again, or carry on in rehearsal, with one thing changed and no real"
            + " action repeated"
        /// Said on the rows about one run when today has no run to open them on.
        public static let noRunYet: AppWords = "No run today yet"
        /// The heading of the evidence rows.
        public static let evidence: AppWords = "Evidence"
        /// The safety record row's name.
        public static let safetyRecord: AppWords = "Safety record"
        /// The line under that row's name.
        public static let safetyRecordDetail: AppWords =
            "Every allow, ask and deny, with the rule that decided it"
        /// The kill tests row's name.
        public static let killTests: AppWords = "Kill tests"
        /// The line under that row's name.
        public static let killTestsDetail: AppWords =
            "The proof that a kill loses nothing and does nothing twice"
        /// The machinery row's name.
        public static let machinery: AppWords = "How the machinery ran"
        /// The line under that row's name.
        public static let machineryDetail: AppWords =
            "Speed, the share of text read from cache, runs stopped for repeating"
        /// The improvement row's name.
        public static let improvement: AppWords = "Improvement"
        /// The line under that row's name.
        public static let improvementDetail: AppWords =
            "Each change being tried, gate results task by task, every version and what differs"
            + " between two"
        /// The words row's name.
        public static let words: AppWords = "Words the app uses"
        /// The line under that row's name.
        public static let wordsDetail: AppWords = "Each everyday word beside the term the code uses"
        /// The heading of the rows about building.
        public static let build: AppWords = "Build"
        /// The row that swaps a part.
        public static let parts: AppWords = "Swap a part"
        /// The line under that row's name.
        public static let partsDetail: AppWords =
            "A model, a data store, a chat channel or a tool, with the tests it must pass"
        /// The trial copy row's name.
        public static let trial: AppWords = "Trial copy"
        /// The line under that row's name.
        public static let trialDetail: AppWords =
            "A second Lamplighter to try things on. Its own data, chat and caps"
        /// Said while the trial copy starts.
        public static let trialOpening: AppWords = "Starting the trial copy"
        /// Said in an app that cannot start the trial copy.
        public static let trialNotFromHere: AppWords = "Open it from your own Lamplighter"
        /// Said when the start command ended without starting it.
        public static let trialDidNotStart: AppWords = "The trial copy did not start."
        /// Said when the start command could not run at all.
        public static let trialCouldNotRun: AppWords = "The command that starts it could not run."
        /// Said when the socket's folder failed the safety check.
        public static let trialUnsafeFolder: AppWords =
            "Its socket is in a folder another account could change, so the app did not open it."
        /// Said when the trial copy started and its link failed.
        public static let trialDidNotLink: AppWords =
            "It started, and did not answer as a trial copy."
    }

    /// "Words the app uses".
    public enum Words {
        /// The page's title.
        public static let title: AppWords = "Words the app uses"
        /// The line under the title.
        public static let lead: AppWords =
            "Each everyday word stands for exactly one term in the code, and no term has two"
            + " everyday words. Here and elsewhere in Developer, the exact term and its id stand"
            + " beside the word."
        /// The line under the list.
        public static let foot: AppWords =
            "Every other word is the brief's own: job, run, step, check, question, private, undo,"
            + " memory, skill, connector, work folder."
    }
}
