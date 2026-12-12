import { AskBri } from '@/components/ask-bri';
import { ProtectedIntelligenceWorkspace } from '@/components/protected-intelligence-workspace';

export const dynamic = 'force-dynamic';

export default function IntelligencePage() {
  const value = process.env.BRI_UI_AI_ANSWERS;
  const mode = value === 'gateway' || value === 'deterministic' ? value : 'off';
  return <ProtectedIntelligenceWorkspace ask={<AskBri mode={mode} />} />;
}
