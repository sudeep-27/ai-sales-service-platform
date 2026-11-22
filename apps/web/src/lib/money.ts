/**
 * Exact money arithmetic on decimal strings using integer paise (BigInt).
 * Never use floating point for money (docs/DECISIONS.md ADR-007).
 */
const MONEY = /^(-)?(\d+)(?:\.(\d{1,2}))?$/;

export function toPaise(amount: string): bigint {
  const match = MONEY.exec(amount.trim());
  if (!match) throw new Error(`Invalid money amount: ${amount}`);
  const [, sign, rupees, fraction = ""] = match;
  const paise = BigInt(rupees ?? "0") * 100n + BigInt(fraction.padEnd(2, "0") || "0");
  return sign ? -paise : paise;
}

export function fromPaise(paise: bigint): string {
  const negative = paise < 0n;
  const abs = negative ? -paise : paise;
  const rupees = abs / 100n;
  const fraction = (abs % 100n).toString().padStart(2, "0");
  return `${negative ? "-" : ""}${rupees}.${fraction}`;
}

/** Sum decimal-string amounts exactly; nulls are skipped. */
export function sumMoney(amounts: readonly (string | null)[]): string {
  return fromPaise(
    amounts.reduce<bigint>((total, a) => (a === null ? total : total + toPaise(a)), 0n),
  );
}
