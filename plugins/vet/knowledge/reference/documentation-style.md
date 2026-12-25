<!-- Copied by scripts/vet_build_cards.py from plugins/dev-team/knowledge/documentation-style.md. Do not edit by hand. -->

# Documentation Style

Rules for prose that dev-team skills and agents write or review: READMEs, guides, design docs, specs, ADRs, and reference text.

## The three rules

1. **Follow the Google Developer Documentation Style Guide.**
2. **Write in Simplified Technical English that follows ASD-STE100 Issue 9 (January 2025).**
3. **Apply Zinsser's four principles: clarity, simplicity, brevity, and humanity.**

When they conflict, the Google guide decides formatting and mechanics. The STE rules decide words, grammar, and sentence form. Zinsser decides how the prose reads within those limits.

## Google style — mechanics

- Address the reader as "you". Use active voice and present tense.
- Use sentence case for headings. Make link text describe the target, never "here".
- Use the serial comma. Use "for example", not "e.g.".
- Use numbered lists for ordered steps and bulleted lists for unordered items.
- Format code, file names, and commands as code. Bold UI labels.
- Cut "please", "simply", "just", "easy", and "obviously".
- Use "can" for ability and possibility. Use "must" only for a hard requirement.

## ASD-STE100 Issue 9 rules

Write all documentation prose to these rules.

- Words (rules 1.x):
  - Use only approved dictionary words, technical nouns, and technical verbs.
  - Use an approved word only as its approved part of speech and with its approved meaning.
  - Do not use technical nouns as verbs. Do not use technical verbs as nouns.
  - Do not use regional, slang, or jargon words as technical nouns. Do not use different technical nouns for the same item.
  - Write code identifiers, file names, and tool names exactly as they are.
  - Use American English spelling.
- Multi-word nouns (rules 2.x): Write multi-word nouns of no more than three words. If a technical noun has more than three words, write it in full once. Then give a shorter form or use hyphens.
- Verbs (rules 3.x):
  - Use only these forms: infinitive, imperative, simple present, simple past, simple future, and past participle (as an adjective only).
  - Do not use auxiliary verbs to make complex verb constructions.
  - Use the "-ing" form only as a technical noun or as a modifier in a technical noun.
  - Use the active voice. In descriptive text, use the passive voice only when the agent is unknown.
  - Use an approved verb to describe an action, not a noun.
- Sentences (rules 4.x): Do not omit words or use contractions to make sentences shorter. Use a vertical list for complex text. Use an article (the, a, an) or a demonstrative adjective (this, these) before a noun, when applicable.
- Procedures (rules 5.x):
  - Use a maximum of 20 words in each sentence.
  - Write instructions in the imperative form.
  - Write only one instruction in each sentence, unless two or more actions occur at the same time.
  - If the reader must know a condition first, start with the condition. Then add a comma and the command.
  - Write notes only to give information, not instructions.
- Descriptive text (rules 6.x): Use a maximum of 25 words in each sentence. Write only one topic in each paragraph. Write no more than six sentences in each paragraph.
- Punctuation (rules 8.x): Do not use the semicolon (;).

These repository rules add to the STE rules:

- Use the plain word: "use", not "utilize".
- Pick one term for each concept and keep it (see the `ubiquitous-language` skill).
- Repeat the noun instead of an unclear "it" or "this".
- State a prohibition as a direct command: "Do not push to `main`."

Review enforces these rules. No script checks them yet. A script for the checkable rules is a separate follow-up. A script can check sentence length (rules 5.x and 6.x), paragraph length (rule 6.x), contractions (rule 4.x), and the semicolon (rule 8.x). Rule 1.x needs the STE dictionary, which this repository does not hold.

Rules 2.x and 3.x need grammar analysis. The other rules in groups 4.x, 5.x and 6.x also need grammar analysis. These are article use, omitted words, vertical lists, imperative form, one instruction in each sentence, condition-first order, notes that only give information, and one topic in each paragraph.

## Zinsser's four principles

- **Clarity.** Say what you mean. If a sentence can be read two ways, rewrite it.
- **Simplicity.** Use the short word and the plain construction. Remove jargon the reader does not need.
- **Brevity.** Delete every word that does no work: qualifiers, throat-clearing, repeated points.
- **Humanity.** Write as one person to another. Keep a natural voice and respect the reader's time.
