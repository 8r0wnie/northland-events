/**
 * Northland Events — emailed press releases → the calendar's inbox.
 *
 * Google Apps Script, free. It runs in the Gmail account that receives press
 * releases (a dedicated free account, e.g. a new "northland events" Gmail, so
 * the owner's own address is never published). Every 10 minutes it posts each
 * new inbox message to the calendar Worker, which files it under /admin →
 * Submitted events. The next scrape reads its event(s) into the review queue.
 * Setup: docs/DEPLOY.md §13.
 *
 *   Script properties (Project Settings → Script properties):
 *     INBOUND_URL     https://northland-events.cbrown21.workers.dev/api/inbound
 *     INBOUND_SECRET  the same value as the Worker secret INBOUND_SECRET
 *   Trigger: forwardNewMail, time-driven, every 10 minutes.
 *
 * Sent threads get the Gmail label "sent-to-calendar", so nothing is sent
 * twice. Attachments are listed by name only (not read).
 */
const LABEL = "sent-to-calendar";

function forwardNewMail() {
  const props = PropertiesService.getScriptProperties();
  const url = props.getProperty("INBOUND_URL");
  const secret = props.getProperty("INBOUND_SECRET");
  if (!url || !secret) throw new Error("Set INBOUND_URL and INBOUND_SECRET in Script properties");
  const label = GmailApp.getUserLabelByName(LABEL) || GmailApp.createLabel(LABEL);
  const threads = GmailApp.search(`in:inbox -label:${LABEL} newer_than:14d`, 0, 20);
  for (const thread of threads) {
    const messages = thread.getMessages().filter((m) => !m.isDraft());
    const batch = messages.map((m) => ({
      from: m.getFrom().replace(/^.*<([^>]+)>.*$/, "$1"),
      subject: m.getSubject(),
      date: m.getDate().toISOString(),
      text: m.getPlainBody(),
      html: m.getPlainBody() ? "" : m.getBody(),
      attachments: m.getAttachments().map((a) => a.getName()),
    }));
    const res = UrlFetchApp.fetch(url, {
      method: "post",
      contentType: "application/json",
      headers: { "X-Inbound-Key": secret },
      payload: JSON.stringify({ messages: batch }),
      muteHttpExceptions: true,
    });
    if (res.getResponseCode() !== 200) {
      console.log(`not sent (${res.getResponseCode()}): ${res.getContentText().slice(0, 200)}`);
      return;   // try again next run
    }
    thread.addLabel(label);
  }
}
