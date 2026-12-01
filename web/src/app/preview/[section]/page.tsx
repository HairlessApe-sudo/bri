import { notFound } from 'next/navigation';
import { ProductPreview, previewSections, type PreviewSection } from '@/components/product-preview';

export default async function PreviewSectionPage({ params }: { params: Promise<{ section: string }> }) {
  const { section } = await params;
  if (!previewSections.includes(section as PreviewSection)) notFound();
  return <ProductPreview section={section as PreviewSection} />;
}
