import { useState, useEffect, type FormEvent } from "react";
import {
  Briefcase,
  CheckCircle2,
  Compass,
  Edit3,
  GraduationCap,
  Save,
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

export function ProfilePage() {
  const { user, profile, updateProfile, refreshProfile } = useAuth();

  const [isEditing, setIsEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Editable fields
  const [fullName, setFullName] = useState(profile?.full_name || user?.full_name || "");
  const [institution, setInstitution] = useState(profile?.institution || "");
  const [educationLevel, setEducationLevel] = useState(profile?.education_level || "");
  const [degree, setDegree] = useState(profile?.degree || "");
  const [specialization, setSpecialization] = useState(profile?.specialization || "");
  const [graduationYear, setGraduationYear] = useState<number>(profile?.graduation_year || 2026);
  const [currentYearOfStudy, setCurrentYearOfStudy] = useState<number>(profile?.current_year_of_study || 3);
  const [preferredCareer, setPreferredCareer] = useState(profile?.preferred_career || "");
  const [weeklyLearningHours, setWeeklyLearningHours] = useState<number>(profile?.weekly_learning_hours || 15);
  const [targetTimeline, setTargetTimeline] = useState(profile?.target_timeline || "6 months");

  useEffect(() => {
    if (profile) {
      setFullName(profile.full_name || user?.full_name || "");
      setInstitution(profile.institution || "");
      setEducationLevel(profile.education_level || "");
      setDegree(profile.degree || "");
      setSpecialization(profile.specialization || "");
      setGraduationYear(profile.graduation_year || 2026);
      setCurrentYearOfStudy(profile.current_year_of_study || 3);
      setPreferredCareer(profile.preferred_career || "");
      setWeeklyLearningHours(profile.weekly_learning_hours || 15);
      setTargetTimeline(profile.target_timeline || "6 months");
    }
  }, [profile, user]);

  const handleSave = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setSuccessMessage(null);

    try {
      await updateProfile({
        full_name: fullName.trim(),
        institution: institution.trim(),
        education_level: educationLevel.trim(),
        degree: degree.trim(),
        specialization: specialization.trim() || undefined,
        graduation_year: Number(graduationYear),
        current_year_of_study: Number(currentYearOfStudy),
        preferred_career: preferredCareer.trim(),
        weekly_learning_hours: Number(weeklyLearningHours),
        target_timeline: targetTimeline.trim(),
      });
      setSuccessMessage("Student profile successfully updated!");
      setIsEditing(false);
      await refreshProfile();
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.detail);
      } else if (err instanceof Error) {
        setError(err.message);
      } else {
        setError("Failed to update profile. Please check your inputs.");
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      {/* Top Header Card */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="font-display text-2xl font-bold tracking-tight sm:text-3xl">Student Profile</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Manage your verified identity, educational background, and learning parameters.
          </p>
        </div>

        <div>
          {!isEditing ? (
            <Button onClick={() => setIsEditing(true)} className="gap-2">
              <Edit3 className="h-4 w-4" />
              Edit Profile
            </Button>
          ) : (
            <Button variant="outline" onClick={() => setIsEditing(false)} className="gap-2">
              <X className="h-4 w-4" />
              Cancel
            </Button>
          )}
        </div>
      </div>

      {successMessage && (
        <div
          role="status"
          className="flex items-center gap-2 rounded-lg border border-emerald-500/40 bg-emerald-500/10 p-3 text-sm text-emerald-300"
        >
          <CheckCircle2 className="h-4 w-4 text-emerald-400" />
          <span>{successMessage}</span>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-destructive/50 bg-destructive/10 p-3 text-sm text-destructive"
        >
          {error}
        </div>
      )}

      {/* Main Profile Info / Edit Form */}
      <form onSubmit={handleSave} className="space-y-6">
        {/* Academic Details Card */}
        <Card className="border-white/10 bg-navy-900/70 shadow-glow">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base font-semibold">
              <GraduationCap className="h-5 w-5 text-primary" />
              Academic Affiliation & Degree
            </CardTitle>
            <CardDescription>Official institution and degree progression</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="profFullName">Full Name</Label>
                {isEditing ? (
                  <Input
                    id="profFullName"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    required
                  />
                ) : (
                  <p className="text-sm font-medium text-foreground">{fullName || "Not provided"}</p>
                )}
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="profEmail">Registered Email</Label>
                <p className="text-sm text-muted-foreground">{user?.email}</p>
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="profInstitution">Institution / University</Label>
                {isEditing ? (
                  <Input
                    id="profInstitution"
                    value={institution}
                    onChange={(e) => setInstitution(e.target.value)}
                    required
                  />
                ) : (
                  <p className="text-sm font-medium text-foreground">{institution || "Not provided"}</p>
                )}
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="profDegree">Degree Program</Label>
                {isEditing ? (
                  <Input
                    id="profDegree"
                    value={degree}
                    onChange={(e) => setDegree(e.target.value)}
                    required
                  />
                ) : (
                  <p className="text-sm font-medium text-foreground">{degree || "Not provided"}</p>
                )}
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-3">
              <div className="space-y-1.5">
                <Label htmlFor="profSpecialization">Specialization</Label>
                {isEditing ? (
                  <Input
                    id="profSpecialization"
                    value={specialization}
                    onChange={(e) => setSpecialization(e.target.value)}
                  />
                ) : (
                  <p className="text-sm font-medium text-foreground">{specialization || "None"}</p>
                )}
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="profGradYear">Graduation Year</Label>
                {isEditing ? (
                  <Input
                    id="profGradYear"
                    type="number"
                    min={2000}
                    max={2040}
                    value={graduationYear}
                    onChange={(e) => setGraduationYear(Number(e.target.value))}
                    required
                  />
                ) : (
                  <p className="text-sm font-medium text-foreground">{graduationYear}</p>
                )}
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="profYearStudy">Current Year</Label>
                {isEditing ? (
                  <Input
                    id="profYearStudy"
                    type="number"
                    min={1}
                    max={8}
                    value={currentYearOfStudy}
                    onChange={(e) => setCurrentYearOfStudy(Number(e.target.value))}
                    required
                  />
                ) : (
                  <p className="text-sm font-medium text-foreground">Year {currentYearOfStudy}</p>
                )}
              </div>
            </div>
          </CardContent>
        </Card>

        {/* Career Objective Card */}
        <Card className="border-white/10 bg-navy-900/70 shadow-glow">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base font-semibold">
              <Briefcase className="h-5 w-5 text-primary" />
              Career Trajectory & Availability
            </CardTitle>
            <CardDescription>Parameters for the upcoming recommendation engine</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-3">
              <div className="space-y-1.5">
                <Label htmlFor="profCareer">Target Career Role</Label>
                {isEditing ? (
                  <Input
                    id="profCareer"
                    value={preferredCareer}
                    onChange={(e) => setPreferredCareer(e.target.value)}
                    required
                  />
                ) : (
                  <p className="text-sm font-semibold text-primary">{preferredCareer || "Not selected"}</p>
                )}
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="profHours">Weekly Available Hours</Label>
                {isEditing ? (
                  <Input
                    id="profHours"
                    type="number"
                    min={1}
                    max={80}
                    value={weeklyLearningHours}
                    onChange={(e) => setWeeklyLearningHours(Number(e.target.value))}
                    required
                  />
                ) : (
                  <p className="text-sm font-medium text-foreground">{weeklyLearningHours} hours / week</p>
                )}
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="profTimeline">Target Timeline</Label>
                {isEditing ? (
                  <Input
                    id="profTimeline"
                    value={targetTimeline}
                    onChange={(e) => setTargetTimeline(e.target.value)}
                    required
                  />
                ) : (
                  <p className="text-sm font-medium text-foreground">{targetTimeline}</p>
                )}
              </div>
            </div>
          </CardContent>
        </Card>

        {/* Interests & Skills Cards */}
        <div className="grid gap-6 md:grid-cols-2">
          <Card className="border-white/10 bg-navy-900/70">
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-sm font-semibold">
                <Compass className="h-4 w-4 text-primary" />
                Domains of Interest
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="flex flex-wrap gap-2">
                {profile?.interests && profile.interests.length > 0 ? (
                  profile.interests.map((int) => (
                    <Badge key={int} variant="default" className="text-xs">
                      {int}
                    </Badge>
                  ))
                ) : (
                  <p className="text-xs text-muted-foreground">No interest domains registered.</p>
                )}
              </div>
            </CardContent>
          </Card>

          <Card className="border-white/10 bg-navy-900/70">
            <CardHeader className="flex flex-row items-center justify-between">
              <CardTitle className="flex items-center gap-2 text-sm font-semibold">
                <Wrench className="h-4 w-4 text-primary" />
                Self-Reported Technical Skills
              </CardTitle>
              <Badge variant="outline" className="border-amber-500/30 text-amber-300 text-[10px]">
                Self-Reported
              </Badge>
            </CardHeader>
            <CardContent>
              <div className="flex flex-wrap gap-1.5">
                {profile?.self_reported_skills && profile.self_reported_skills.length > 0 ? (
                  profile.self_reported_skills.map((s) => (
                    <Badge key={s} variant="outline" className="bg-navy-800 text-xs">
                      {s}
                    </Badge>
                  ))
                ) : (
                  <p className="text-xs text-muted-foreground">No self-reported skills logged.</p>
                )}
              </div>
            </CardContent>
          </Card>
        </div>

        {isEditing && (
          <div className="flex justify-end gap-3 pt-2">
            <Button type="button" variant="outline" onClick={() => setIsEditing(false)} disabled={saving}>
              Cancel
            </Button>
            <Button type="submit" className="gap-2" disabled={saving}>
              {saving ? "Saving Changes..." : (
                <>
                  <Save className="h-4 w-4" />
                  Save Changes
                </>
              )}
            </Button>
          </div>
        )}
      </form>
    </div>
  );
}
