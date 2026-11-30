import { useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  ArrowLeft,
  ArrowRight,
  Briefcase,
  Check,
  CheckCircle2,
  Clock,
  Compass,
  GraduationCap,
  Info,
  Plus,
  Sparkles,
  User,
  Wrench,
  X,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useAuth } from "@/context/AuthContext";
import { ApiError } from "@/lib/api";
import type { OnboardingData } from "@/types/student";

const INTEREST_OPTIONS = [
  "Artificial Intelligence",
  "Machine Learning",
  "Web Development",
  "Data Science",
  "Cybersecurity",
  "Cloud Computing",
  "Backend Development",
  "Data Engineering",
];

const PRESET_SKILLS = [
  "Python",
  "Java",
  "JavaScript",
  "SQL",
  "HTML",
  "CSS",
  "React",
  "Git",
];

const CAREER_OPTIONS = [
  "AI / Machine Learning Engineer",
  "Full Stack Developer",
  "Backend Engineer",
  "Frontend Developer",
  "Data Scientist",
  "Data Engineer",
  "Cloud Solutions Architect",
  "DevOps & Platform Engineer",
  "Cybersecurity Analyst",
];

const EDUCATION_LEVELS = [
  "Undergraduate (Bachelor's)",
  "Postgraduate (Master's)",
  "Diploma",
  "Doctorate (Ph.D.)",
  "High School / Secondary",
  "Other",
];

export function OnboardingPage() {
  const { user, profile, completeOnboarding } = useAuth();
  const navigate = useNavigate();

  const [step, setStep] = useState<number>(1);
  const totalSteps = 6;

  // Form states initialized with existing user/profile data if available
  const [fullName, setFullName] = useState(user?.full_name || profile?.full_name || "");
  const [educationLevel, setEducationLevel] = useState(profile?.education_level || "Undergraduate (Bachelor's)");
  const [degree, setDegree] = useState(profile?.degree || "B.Tech Computer Science");
  const [specialization, setSpecialization] = useState(profile?.specialization || "Software Engineering");
  const [institution, setInstitution] = useState(profile?.institution || "");

  const [graduationYear, setGraduationYear] = useState<number>(profile?.graduation_year || 2026);
  const [currentYearOfStudy, setCurrentYearOfStudy] = useState<number>(profile?.current_year_of_study || 3);

  const [interests, setInterests] = useState<string[]>(
    profile?.interests && profile.interests.length > 0 ? profile.interests : ["Artificial Intelligence", "Web Development"]
  );

  const [skills, setSkills] = useState<string[]>(
    profile?.self_reported_skills && profile.self_reported_skills.length > 0 ? profile.self_reported_skills : ["Python", "JavaScript"]
  );
  const [customSkillInput, setCustomSkillInput] = useState("");

  const [preferredCareer, setPreferredCareer] = useState(profile?.preferred_career || "Full Stack Developer");
  const [weeklyLearningHours, setWeeklyLearningHours] = useState<number>(profile?.weekly_learning_hours || 15);
  const [targetTimeline, setTargetTimeline] = useState(profile?.target_timeline || "6 months");

  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Toggle selection helper
  const toggleInterest = (item: string) => {
    setInterests((prev) =>
      prev.includes(item) ? prev.filter((i) => i !== item) : [...prev, item]
    );
  };

  const toggleSkill = (item: string) => {
    setSkills((prev) =>
      prev.includes(item) ? prev.filter((s) => s !== item) : [...prev, item]
    );
  };

  const addCustomSkill = () => {
    const trimmed = customSkillInput.trim();
    if (trimmed && !skills.includes(trimmed)) {
      setSkills((prev) => [...prev, trimmed]);
      setCustomSkillInput("");
    }
  };

  const removeSkill = (skillToRemove: string) => {
    setSkills((prev) => prev.filter((s) => s !== skillToRemove));
  };

  // Step validation
  const validateStep = (currentStep: number): boolean => {
    setError(null);
    if (currentStep === 1) {
      if (!fullName.trim()) {
        setError("Please provide your full name.");
        return false;
      }
      if (!institution.trim()) {
        setError("Please enter your academic institution or university.");
        return false;
      }
      if (!degree.trim()) {
        setError("Please enter your degree program.");
        return false;
      }
    } else if (currentStep === 2) {
      if (!graduationYear || graduationYear < 1980 || graduationYear > 2040) {
        setError("Please enter a valid graduation year.");
        return false;
      }
      if (!currentYearOfStudy || currentYearOfStudy < 1 || currentYearOfStudy > 8) {
        setError("Please enter your current year of study (1 to 8).");
        return false;
      }
    } else if (currentStep === 3) {
      if (interests.length === 0) {
        setError("Please select at least one career/technology interest.");
        return false;
      }
    } else if (currentStep === 5) {
      if (!preferredCareer.trim()) {
        setError("Please specify your target preferred career role.");
        return false;
      }
      if (!weeklyLearningHours || weeklyLearningHours < 1) {
        setError("Please enter your estimated weekly available learning hours.");
        return false;
      }
    }
    return true;
  };

  const handleNext = () => {
    if (validateStep(step)) {
      setStep((prev) => Math.min(prev + 1, totalSteps));
    }
  };

  const handleBack = () => {
    setError(null);
    setStep((prev) => Math.max(prev - 1, 1));
  };

  const handleFinalSubmit = async () => {
    if (!validateStep(1) || !validateStep(2) || !validateStep(3) || !validateStep(5)) {
      return;
    }

    setSubmitting(true);
    setError(null);

    const onboardingPayload: OnboardingData = {
      full_name: fullName.trim(),
      education_level: educationLevel,
      degree: degree.trim(),
      specialization: specialization.trim() || undefined,
      institution: institution.trim(),
      graduation_year: Number(graduationYear),
      current_year_of_study: Number(currentYearOfStudy),
      interests,
      self_reported_skills: skills,
      preferred_career: preferredCareer.trim(),
      weekly_learning_hours: Number(weeklyLearningHours),
      target_timeline: targetTimeline,
    };

    try {
      await completeOnboarding(onboardingPayload);
      navigate("/dashboard", { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.detail);
      } else if (err instanceof Error) {
        setError(err.message);
      } else {
        setError("Failed to submit onboarding profile. Please check your inputs.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto max-w-3xl py-6 px-4">
      {/* Header & Stepper Progress */}
      <div className="mb-8 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <Badge variant="default" className="gap-1">
                <Sparkles className="h-3 w-3" />
                Adaptive Onboarding
              </Badge>
              <span className="text-xs text-muted-foreground">
                Step {step} of {totalSteps}
              </span>
            </div>
            <h1 className="mt-2 font-display text-2xl font-bold tracking-tight sm:text-3xl">
              Student Profile & Baseline Intelligence
            </h1>
          </div>
        </div>

        {/* Visual Progress Bar */}
        <div className="h-2 w-full overflow-hidden rounded-full bg-secondary">
          <div
            className="h-full bg-gradient-to-r from-violet-500 to-primary transition-all duration-300"
            style={{ width: `${(step / totalSteps) * 100}%` }}
          />
        </div>

        {/* Step Tabs indicator */}
        <div className="grid grid-cols-6 gap-1 text-center text-[11px] font-medium text-muted-foreground sm:text-xs">
          <span className={step >= 1 ? "text-primary font-semibold" : ""}>Personal</span>
          <span className={step >= 2 ? "text-primary font-semibold" : ""}>Academics</span>
          <span className={step >= 3 ? "text-primary font-semibold" : ""}>Interests</span>
          <span className={step >= 4 ? "text-primary font-semibold" : ""}>Skills</span>
          <span className={step >= 5 ? "text-primary font-semibold" : ""}>Goals</span>
          <span className={step >= 6 ? "text-primary font-semibold" : ""}>Review</span>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="mb-6 rounded-lg border border-destructive/50 bg-destructive/10 p-3 text-sm text-destructive"
        >
          {error}
        </div>
      )}

      {/* STEP 1: Personal Information */}
      {step === 1 && (
        <Card className="border-white/10 bg-navy-900/80 shadow-glow">
          <CardHeader>
            <div className="flex items-center gap-2 text-primary">
              <User className="h-5 w-5" />
              <CardTitle>Personal & Higher Education</CardTitle>
            </div>
            <CardDescription>
              Tell us about your educational background and where you are pursuing your studies.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="fullName">Full Name</Label>
              <Input
                id="fullName"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="e.g. Maya Patel"
                required
              />
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="educationLevel">Education Level</Label>
                <select
                  id="educationLevel"
                  className="flex h-10 w-full rounded-lg border border-border bg-secondary/50 px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                  value={educationLevel}
                  onChange={(e) => setEducationLevel(e.target.value)}
                >
                  {EDUCATION_LEVELS.map((lvl) => (
                    <option key={lvl} value={lvl} className="bg-navy-900">
                      {lvl}
                    </option>
                  ))}
                </select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="institution">College / Institution</Label>
                <Input
                  id="institution"
                  value={institution}
                  onChange={(e) => setInstitution(e.target.value)}
                  placeholder="e.g. Stanford University / IIT Delhi"
                  required
                />
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="degree">Degree Program</Label>
                <Input
                  id="degree"
                  value={degree}
                  onChange={(e) => setDegree(e.target.value)}
                  placeholder="e.g. B.S. in Computer Science"
                  required
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="specialization">Major / Specialization (Optional)</Label>
                <Input
                  id="specialization"
                  value={specialization}
                  onChange={(e) => setSpecialization(e.target.value)}
                  placeholder="e.g. Systems & AI"
                />
              </div>
            </div>
          </CardContent>
        </Card>
      )}

      {/* STEP 2: Academic Information */}
      {step === 2 && (
        <Card className="border-white/10 bg-navy-900/80 shadow-glow">
          <CardHeader>
            <div className="flex items-center gap-2 text-primary">
              <GraduationCap className="h-5 w-5" />
              <CardTitle>Academic Timeline</CardTitle>
            </div>
            <CardDescription>
              Help CareerOS understand your graduation timeline so we can calibrate internship and job readiness milestones.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="graduationYear">Expected Graduation Year</Label>
                <Input
                  id="graduationYear"
                  type="number"
                  min={2020}
                  max={2035}
                  value={graduationYear}
                  onChange={(e) => setGraduationYear(Number(e.target.value))}
                  required
                />
                <span className="text-xs text-muted-foreground">e.g. 2025, 2026, 2027</span>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="currentYearOfStudy">Current Year of Study</Label>
                <select
                  id="currentYearOfStudy"
                  className="flex h-10 w-full rounded-lg border border-border bg-secondary/50 px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                  value={currentYearOfStudy}
                  onChange={(e) => setCurrentYearOfStudy(Number(e.target.value))}
                >
                  <option value={1} className="bg-navy-900">1st Year (Freshman)</option>
                  <option value={2} className="bg-navy-900">2nd Year (Sophomore)</option>
                  <option value={3} className="bg-navy-900">3rd Year (Junior)</option>
                  <option value={4} className="bg-navy-900">4th Year (Senior)</option>
                  <option value={5} className="bg-navy-900">5th+ Year / Final Year</option>
                </select>
              </div>
            </div>
          </CardContent>
        </Card>
      )}

      {/* STEP 3: Interests */}
      {step === 3 && (
        <Card className="border-white/10 bg-navy-900/80 shadow-glow">
          <CardHeader>
            <div className="flex items-center gap-2 text-primary">
              <Compass className="h-5 w-5" />
              <CardTitle>Technology & Career Domains</CardTitle>
            </div>
            <CardDescription>
              Select the technology areas you are passionate about exploring or mastering. (Select multiple)
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="grid gap-3 sm:grid-cols-2">
              {INTEREST_OPTIONS.map((item) => {
                const selected = interests.includes(item);
                return (
                  <button
                    key={item}
                    type="button"
                    onClick={() => toggleInterest(item)}
                    className={`flex items-center justify-between rounded-xl border p-4 text-left transition-all ${
                      selected
                        ? "border-primary bg-primary/15 text-foreground shadow-glow"
                        : "border-white/5 bg-secondary/30 text-muted-foreground hover:border-white/20 hover:text-foreground"
                    }`}
                  >
                    <span className="text-sm font-medium">{item}</span>
                    <div
                      className={`flex h-5 w-5 items-center justify-center rounded-md border ${
                        selected ? "border-primary bg-primary text-primary-foreground" : "border-white/20"
                      }`}
                    >
                      {selected && <Check className="h-3.5 w-3.5" />}
                    </div>
                  </button>
                );
              })}
            </div>
          </CardContent>
        </Card>
      )}

      {/* STEP 4: Existing Skills (Self-reported) */}
      {step === 4 && (
        <Card className="border-white/10 bg-navy-900/80 shadow-glow">
          <CardHeader>
            <div className="flex items-center gap-2 text-primary">
              <Wrench className="h-5 w-5" />
              <CardTitle>Existing Technical Skills</CardTitle>
            </div>
            <CardDescription>
              Indicate the languages, frameworks, or tools you have worked with previously.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-5">
            {/* Disclaimer Alert */}
            <div className="flex items-start gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 p-3.5 text-xs text-amber-200">
              <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
              <p>
                <strong>Self-Reported Baseline:</strong> Skills selected here represent your self-reported familiarity.
                In Phase 3, you will take adaptive, evidence-based technical assessments to verify your practical proficiency.
              </p>
            </div>

            <div>
              <Label className="mb-2 block text-xs uppercase tracking-wider text-muted-foreground">
                Common Tech Stack
              </Label>
              <div className="flex flex-wrap gap-2">
                {PRESET_SKILLS.map((skill) => {
                  const active = skills.includes(skill);
                  return (
                    <button
                      key={skill}
                      type="button"
                      onClick={() => toggleSkill(skill)}
                      className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition-all ${
                        active
                          ? "border-primary bg-primary/20 text-primary shadow-glow"
                          : "border-white/10 bg-secondary/40 text-muted-foreground hover:border-white/20 hover:text-foreground"
                      }`}
                    >
                      {active ? <Check className="h-3 w-3" /> : <Plus className="h-3 w-3" />}
                      {skill}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Custom skill adder */}
            <div className="space-y-2">
              <Label htmlFor="customSkill">Add other skills or tools</Label>
              <div className="flex gap-2">
                <Input
                  id="customSkill"
                  value={customSkillInput}
                  onChange={(e) => setCustomSkillInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      addCustomSkill();
                    }
                  }}
                  placeholder="e.g. C++, FastAPI, AWS, Tailwind"
                />
                <Button type="button" variant="secondary" onClick={addCustomSkill}>
                  Add
                </Button>
              </div>
            </div>

            {/* Selected Skills Chips */}
            {skills.length > 0 && (
              <div className="rounded-xl border border-white/5 bg-secondary/20 p-3">
                <span className="text-xs text-muted-foreground">Your self-reported skills ({skills.length}):</span>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {skills.map((s) => (
                    <Badge key={s} variant="outline" className="gap-1 bg-navy-800 text-xs">
                      {s}
                      <button
                        type="button"
                        aria-label={`Remove ${s}`}
                        onClick={() => removeSkill(s)}
                        className="text-muted-foreground hover:text-destructive"
                      >
                        <X className="h-3 w-3" />
                      </button>
                    </Badge>
                  ))}
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* STEP 5: Career Preferences */}
      {step === 5 && (
        <Card className="border-white/10 bg-navy-900/80 shadow-glow">
          <CardHeader>
            <div className="flex items-center gap-2 text-primary">
              <Briefcase className="h-5 w-5" />
              <CardTitle>Career Goals & Time Commitment</CardTitle>
            </div>
            <CardDescription>
              Help CareerOS understand your target position and how much time you can realistically dedicate each week.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="preferredCareer">Target Career Role</Label>
              <select
                id="preferredCareer"
                className="flex h-10 w-full rounded-lg border border-border bg-secondary/50 px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                value={preferredCareer}
                onChange={(e) => setPreferredCareer(e.target.value)}
              >
                {CAREER_OPTIONS.map((role) => (
                  <option key={role} value={role} className="bg-navy-900">
                    {role}
                  </option>
                ))}
              </select>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="weeklyHours" className="flex items-center gap-1.5">
                  <Clock className="h-4 w-4 text-primary" />
                  Weekly Available Study Hours
                </Label>
                <Input
                  id="weeklyHours"
                  type="number"
                  min={1}
                  max={80}
                  value={weeklyLearningHours}
                  onChange={(e) => setWeeklyLearningHours(Number(e.target.value))}
                  required
                />
                <span className="text-xs text-muted-foreground">Hours dedicated to upskilling each week</span>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="targetTimeline">Target Readiness Timeline</Label>
                <select
                  id="targetTimeline"
                  className="flex h-10 w-full rounded-lg border border-border bg-secondary/50 px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                  value={targetTimeline}
                  onChange={(e) => setTargetTimeline(e.target.value)}
                >
                  <option value="3 months" className="bg-navy-900">3 Months (Intensive)</option>
                  <option value="6 months" className="bg-navy-900">6 Months (Standard semester)</option>
                  <option value="1 year" className="bg-navy-900">1 Year (Long-term growth)</option>
                  <option value="Immediate" className="bg-navy-900">Immediate (Actively interviewing)</option>
                </select>
              </div>
            </div>
          </CardContent>
        </Card>
      )}

      {/* STEP 6: Confirmation & Review */}
      {step === 6 && (
        <Card className="border-white/10 bg-navy-900/80 shadow-glow">
          <CardHeader>
            <div className="flex items-center gap-2 text-primary">
              <CheckCircle2 className="h-5 w-5" />
              <CardTitle>Review & Confirm Your Baseline Profile</CardTitle>
            </div>
            <CardDescription>
              Verify your information before finalizing your baseline profile. You can edit any details later from your profile.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-5">
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="rounded-xl border border-white/5 bg-secondary/30 p-4 space-y-1">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-medium text-muted-foreground uppercase tracking-wider">Candidate</span>
                  <button
                    type="button"
                    onClick={() => setStep(1)}
                    className="text-xs text-primary hover:underline"
                  >
                    Edit
                  </button>
                </div>
                <p className="font-semibold">{fullName}</p>
                <p className="text-xs text-muted-foreground">{institution}</p>
                <p className="text-xs text-muted-foreground">{degree} • {specialization}</p>
              </div>

              <div className="rounded-xl border border-white/5 bg-secondary/30 p-4 space-y-1">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-medium text-muted-foreground uppercase tracking-wider">Target Goal</span>
                  <button
                    type="button"
                    onClick={() => setStep(5)}
                    className="text-xs text-primary hover:underline"
                  >
                    Edit
                  </button>
                </div>
                <p className="font-semibold text-primary">{preferredCareer}</p>
                <p className="text-xs text-muted-foreground">{weeklyLearningHours} hrs/week • {targetTimeline}</p>
                <p className="text-xs text-muted-foreground">Class of {graduationYear} (Year {currentYearOfStudy})</p>
              </div>
            </div>

            <div className="rounded-xl border border-white/5 bg-secondary/30 p-4 space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-muted-foreground uppercase tracking-wider">Domains of Interest</span>
                <button
                  type="button"
                  onClick={() => setStep(3)}
                  className="text-xs text-primary hover:underline"
                >
                  Edit
                </button>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {interests.map((int) => (
                  <Badge key={int} variant="default" className="text-xs">
                    {int}
                  </Badge>
                ))}
              </div>
            </div>

            <div className="rounded-xl border border-white/5 bg-secondary/30 p-4 space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-muted-foreground uppercase tracking-wider">Self-Reported Skills</span>
                <button
                  type="button"
                  onClick={() => setStep(4)}
                  className="text-xs text-primary hover:underline"
                >
                  Edit
                </button>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {skills.length > 0 ? (
                  skills.map((s) => (
                    <Badge key={s} variant="outline" className="bg-navy-800 text-xs">
                      {s}
                    </Badge>
                  ))
                ) : (
                  <span className="text-xs text-muted-foreground">No prior skills listed (starting from fundamentals)</span>
                )}
              </div>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Navigation Controls */}
      <div className="mt-6 flex items-center justify-between">
        {step > 1 ? (
          <Button type="button" variant="outline" onClick={handleBack} disabled={submitting}>
            <ArrowLeft className="mr-2 h-4 w-4" />
            Back
          </Button>
        ) : (
          <div />
        )}

        {step < totalSteps ? (
          <Button type="button" onClick={handleNext}>
            Continue
            <ArrowRight className="ml-2 h-4 w-4" />
          </Button>
        ) : (
          <Button
            type="button"
            className="gap-2 bg-primary font-medium shadow-glow hover:bg-primary/90"
            onClick={handleFinalSubmit}
            disabled={submitting}
          >
            {submitting ? (
              "Saving Profile..."
            ) : (
              <>
                Complete Onboarding
                <Check className="h-4 w-4" />
              </>
            )}
          </Button>
        )}
      </div>
    </div>
  );
}
