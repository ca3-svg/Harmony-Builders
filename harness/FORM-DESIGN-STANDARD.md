# Munzil form design standard

Use this standard for every new or redesigned form. It adapts the UX Collective article [Text fields & Forms design](https://uxdesign.cc/text-fields-forms-design-ui-components-series-2b32b2beebd0) to the Munzil Homebook.

## Content and structure

- Ask only for data needed for the current task; do not ask for the same fact twice.
- Group related questions under short, specific headings.
- Keep a visible label above every field. Use placeholders only for examples or formats, never as the only label.
- Put short helper text and validation messages immediately beside the field they explain.
- Size controls according to the answer and expose units in the label or control.
- Reveal optional or conditional questions only when they become relevant.

## Control choice

- Use a radio group for one answer from a short, bounded set, and a checkbox for each independent choice.
- Use a searchable picker when the user must find one or more items in a long list.
- Use suitable HTML input types and mobile keyboard hints for email, phone, URL, date, currency, and numeric values.
- Prefer structured choices where the app knows the valid answer set; retain a clear “Other” or note field when real values can vary.
- Keep native HTML semantics and keyboard behavior. Styling must preserve a visible checked, focus, disabled, and invalid state.

## Layout and feedback

- Make the fields a single vertical path. Keep desktop context panels outside that path.
- Use a focused section-navigation workspace only for long workflows. Give each section a useful name and show meaningful progress without counting optional unknown values as incomplete.
- Keep short forms compact. Do not put a multi-step workflow in a small popup.
- Validate after a user finishes a field or submits, avoid premature errors, and explain how to correct each error.
- Keep the primary save action clear and reachable. Announce saving, success, and failure with an accessible status.
- Support keyboard navigation, screen-reader labels, reduced motion, and a 44px minimum touch target for primary controls.

## Review checklist for new forms

1. Can a user understand each question and its expected answer without relying on placeholder text?
2. Does each field use the shortest accurate control, with all valid choices discoverable?
3. Are errors local, actionable, and announced accessibly?
4. Does the form fit a 390px viewport without horizontal scrolling?
5. Can every operation be completed with keyboard and touch?
6. Do save, cancel, and errors preserve existing data and drafts?
