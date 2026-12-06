import { describe, it, expect } from "vitest";
import {
  notifyShipped,
  type AuditLog,
  type Customer,
  type Mailer,
  type Shipment,
} from "../src/notify-shipped";

const customer: Customer = { email: "ana@example.com", notificationsOn: true };
const shipment: Shipment = { orderNumber: "O-17", trackingNumber: "1Z999" };

function recordingMailer(): Mailer & { readonly sent: string[] } {
  const sent: string[] = [];
  return {
    sent,
    send: async (to, subject, body) => {
      sent.push(`${to} | ${subject} | ${body}`);
    },
  };
}

const rejectingMailer: Mailer = {
  send: async () => {
    throw new Error("gateway rejected the message");
  },
};

function recordingAudit(): AuditLog & { readonly events: string[] } {
  const events: string[] = [];
  return { events, record: (event) => void events.push(event) };
}

describe("notifyShipped", () => {
  it("emails the customer the order number and the tracking number", async () => {
    const mailer = recordingMailer();
    await notifyShipped(customer, shipment, mailer, recordingAudit());
    expect(mailer.sent).toHaveLength(1);
    expect(mailer.sent[0]).toContain("O-17");
    expect(mailer.sent[0]).toContain("1Z999");
  });

  it("sends nothing when the customer has notifications off", async () => {
    const mailer = recordingMailer();
    await notifyShipped(
      { ...customer, notificationsOn: false },
      shipment,
      mailer,
      recordingAudit(),
    );
    expect(mailer.sent).toHaveLength(0);
  });

  it("writes a failed send to the audit log without raising", async () => {
    const audit = recordingAudit();
    await expect(
      notifyShipped(customer, shipment, rejectingMailer, audit),
    ).resolves.toBeUndefined();
    expect(audit.events).toEqual(["shipment-email-failed"]);
  });
});
