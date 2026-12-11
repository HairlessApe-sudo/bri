import { BRS, BRS_SUPPORT_URL, EXTERNAL_LINK } from '@/lib/site.mjs';

/** The BRI product logo (original BRI artwork). Used only where BRI itself is presented. */
export function BriLogo({ className = 'bri-logo', priority = false }: { className?: string; priority?: boolean }) {
  // eslint-disable-next-line @next/next/no-img-element
  return <img src="/brand/bri-logo-768.png" alt="Black Raven Intelligence (BRI)" width={768} height={390} className={className} fetchPriority={priority ? 'high' : undefined} />;
}

/** Company lockup: raven mark + BLACK RAVEN STUDIOS. Never presented as the product. */
export function CompanyWordmark({ context }: { context?: string }) {
  return <span className="company-wordmark">
    {/* eslint-disable-next-line @next/next/no-img-element */}
    <img src="/brand/raven-mark-96.png" alt="" width={36} height={36} className="raven-mark" />
    <span><span className="company-name">BLACK RAVEN <span>STUDIOS</span></span>{context && <small>{context}</small>}</span>
  </span>;
}

/** The one support destination: the existing BRS client portal, in a new tab. */
export function SupportLink({ className, children = 'Support' }: { className?: string; children?: React.ReactNode }) {
  return <a href={BRS_SUPPORT_URL} className={className} {...EXTERNAL_LINK}>{children}<span className="visually-hidden"> (Black Raven Studios client portal, opens in a new tab)</span></a>;
}

export function CompanyLink({ className, children = BRS.name }: { className?: string; children?: React.ReactNode }) {
  return <a href={BRS.website} className={className} {...EXTERNAL_LINK}>{children}</a>;
}
