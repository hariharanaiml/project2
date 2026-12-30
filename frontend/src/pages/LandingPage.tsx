import { CareerIntelligenceSection } from "@/components/landing/CareerIntelligenceSection";
import { HeroSection } from "@/components/landing/HeroSection";
import {
  EvidencePortfolioSection,
  FinalCtaAndFooter,
  InstitutionsSection,
  MockInterviewsSection,
} from "@/components/landing/InterviewPortfolioInstitutions";
import { LandingNavbar } from "@/components/landing/LandingNavbar";
import {
  ProjectIntelligenceSection,
  ReadinessSimulatorSection,
} from "@/components/landing/ProjectSimulatorSections";
import {
  AdaptiveRoadmapSection,
  SkillPassportSection,
} from "@/components/landing/SkillPassportAndRoadmap";

export function LandingPage() {
  return (
    <div className="broadsheet-root min-h-screen">
      <LandingNavbar />
      <main id="main-content">
        <HeroSection />
        <CareerIntelligenceSection />
        <SkillPassportSection />
        <AdaptiveRoadmapSection />
        <ProjectIntelligenceSection />
        <ReadinessSimulatorSection />
        <MockInterviewsSection />
        <EvidencePortfolioSection />
        <InstitutionsSection />
        <FinalCtaAndFooter />
      </main>
    </div>
  );
}
