import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Clock,
  Layers,
  Send,
} from "lucide-react";

import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import {
  createAssessmentAttempt,
  fetchCareerAssessment,
  submitAssessmentAttempt,
} from "@/lib/phase2Api";
import type { AssessmentPublic } from "@/types/phase2";

export function CareerAssessmentPage() {
  const { careerId } = useParams<{ careerId: string }>();
  const navigate = useNavigate();

  const [assessment, setAssessment] = useState<AssessmentPublic | null>(null);
  const [attemptId, setAttemptId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Assessment taking state
  const [currentIndex, setCurrentIndex] = useState(0);
  const [selectedAnswers, setSelectedAnswers] = useState<Record<string, number>>({});
  const [isReviewMode, setIsReviewMode] = useState(false);
  const [showSubmitConfirmation, setShowSubmitConfirmation] = useState(false);

  useEffect(() => {
    if (!careerId) return;

    let isMounted = true;
    setLoading(true);

    // 1. Fetch assessment questions
    fetchCareerAssessment(careerId)
      .then(async (data) => {
        if (!isMounted) return;
        setAssessment(data);
        setCurrentIndex(0);
        setSelectedAnswers({});
        setIsReviewMode(false);
        setShowSubmitConfirmation(false);

        // 2. Start a fresh attempt
        try {
          const attempt = await createAssessmentAttempt(data.id);
          if (isMounted) {
            setAttemptId(attempt.attempt_id);
            setError(null);
          }
        } catch (attemptErr) {
          if (isMounted) {
            setError(attemptErr instanceof Error ? attemptErr.message : "Failed to start assessment attempt");
          }
        }
      })
      .catch((err) => {
        if (isMounted) {
          setError(err instanceof Error ? err.message : "Failed to load assessment");
        }
      })
      .finally(() => {
        if (isMounted) setLoading(false);
      });

    return () => {
      isMounted = false;
    };
  }, [careerId]);

  const handleSelectOption = (questionId: string, optionIndex: number) => {
    setSelectedAnswers((prev) => ({
      ...prev,
      [questionId]: optionIndex,
    }));
  };

  const currentQuestion = assessment?.questions[currentIndex];
  const totalQuestions = assessment?.questions.length || 0;
  const answeredCount = Object.keys(selectedAnswers).length;
  const progressPercent = totalQuestions > 0 ? (answeredCount / totalQuestions) * 100 : 0;
  const allAnswered = totalQuestions > 0 && answeredCount === totalQuestions;

  const handleSubmit = async () => {
    if (!attemptId || !assessment) return;

    if (!allAnswered) {
      setError(`Please answer all ${totalQuestions} questions before submitting.`);
      setIsReviewMode(true);
      return;
    }

    setSubmitting(true);
    setError(null);

    const submissionPayload = assessment.questions.map((q) => ({
      question_id: q.id,
      selected_option_index: selectedAnswers[q.id],
    }));

    try {
      const result = await submitAssessmentAttempt(attemptId, submissionPayload);
      navigate(`/assessments/attempts/${result.attempt_id}`, { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit assessment");
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="max-w-3xl mx-auto space-y-6 animate-pulse py-8">
        <div className="h-6 w-32 rounded bg-white/10" />
        <div className="h-10 w-3/4 rounded bg-white/10" />
        <div className="h-64 rounded-xl bg-navy-900/40" />
      </div>
    );
  }

  if (error && !assessment) {
    return (
      <div className="max-w-2xl mx-auto py-12 text-center">
        <div className="rounded-xl border border-destructive/20 bg-destructive/10 p-8 text-destructive space-y-3">
          <AlertCircle className="mx-auto h-10 w-10" />
          <h2 className="text-lg font-bold">Assessment Unavailable</h2>
          <p className="text-sm">{error}</p>
          <Button variant="outline" size="sm" onClick={() => navigate("/careers")} className="mt-4">
            Back to Careers
          </Button>
        </div>
      </div>
    );
  }

  if (!assessment || !currentQuestion) {
    return null;
  }

  return (
    <div className="max-w-3xl mx-auto space-y-6 py-4">
      {/* Top Navigation */}
      <div className="flex items-center justify-between">
        <Link to={`/careers/${careerId}`}>
          <Button variant="ghost" size="sm" className="gap-1.5 text-xs text-muted-foreground hover:text-foreground">
            <ArrowLeft className="h-3.5 w-3.5" />
            Exit Assessment
          </Button>
        </Link>

        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <Clock className="h-3.5 w-3.5 text-primary" />
          <span>~{assessment.estimated_minutes} mins</span>
        </div>
      </div>

      {/* Assessment Header */}
      <div className="space-y-1">
        <div className="flex items-center gap-2">
          <Badge variant="outline">{assessment.career_title}</Badge>
          <Badge variant="secondary" className="text-xs">
            {answeredCount} / {totalQuestions} Answered
          </Badge>
        </div>
        <h1 className="font-display text-xl font-bold tracking-tight sm:text-2xl text-foreground">
          {assessment.title}
        </h1>
        <p className="text-xs text-muted-foreground">
          Questions test real technical concepts to benchmark your verified skill profile.
        </p>
      </div>

      {/* Progress Bar */}
      <div className="space-y-1.5">
        <div className="flex items-center justify-between text-xs text-muted-foreground">
          <span>Progress</span>
          <span>{Math.round(progressPercent)}% completed</span>
        </div>
        <Progress value={progressPercent} className="h-2" />
      </div>

      {/* Error alert if validation failed */}
      {error && (
        <div className="rounded-lg border border-destructive/20 bg-destructive/10 p-3 text-xs text-destructive flex items-center gap-2">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Question Selector Tabs */}
      <div className="flex items-center gap-1.5 overflow-x-auto pb-2">
        {assessment.questions.map((q, idx) => {
          const isAnswered = selectedAnswers[q.id] !== undefined;
          const isCurrent = idx === currentIndex;
          return (
            <button
              key={q.id}
              type="button"
              onClick={() => {
                setIsReviewMode(false);
                setCurrentIndex(idx);
              }}
              aria-label={`Question ${idx + 1}${isAnswered ? ", answered" : ", unanswered"}`}
              aria-current={isCurrent ? "step" : undefined}
              className={`h-8 w-8 rounded-lg text-xs font-medium transition-all shrink-0 flex items-center justify-center border ${
                isCurrent
                  ? "border-primary bg-primary text-primary-foreground shadow-glow-sm"
                  : isAnswered
                  ? "border-white/10 bg-secondary/80 text-foreground"
                  : "border-white/5 bg-navy-900/60 text-muted-foreground hover:bg-secondary/40"
              }`}
            >
              {idx + 1}
            </button>
          );
        })}
        <Button
          variant={isReviewMode ? "default" : "outline"}
          size="sm"
          onClick={() => setIsReviewMode(true)}
          className="ml-auto text-xs shrink-0"
        >
          Review All ({answeredCount}/{totalQuestions})
        </Button>
      </div>

      {/* Review Mode vs Active Question Mode */}
      {isReviewMode ? (
        <Card className="border-white/5 bg-navy-900/60">
          <CardHeader>
            <CardTitle className="text-base font-semibold">Review Your Answers Before Submission</CardTitle>
            <CardDescription>
              Verify all questions are answered. Correct answers are scored on the server upon submission.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {assessment.questions.map((q, idx) => {
              const selectedIdx = selectedAnswers[q.id];
              const isAnswered = selectedIdx !== undefined;

              return (
                <button
                  key={q.id}
                  type="button"
                  aria-label={`Review question ${idx + 1}`}
                  onClick={() => {
                    setCurrentIndex(idx);
                    setIsReviewMode(false);
                  }}
                  className={`w-full text-left p-3 rounded-xl border transition-colors flex items-center justify-between gap-4 ${
                    isAnswered
                      ? "border-white/5 bg-secondary/30 hover:bg-secondary/50"
                      : "border-destructive/30 bg-destructive/5 hover:bg-destructive/10"
                  }`}
                >
                  <div className="space-y-1">
                    <p className="text-xs font-semibold text-foreground">
                      Q{idx + 1}: {q.prompt}
                    </p>
                    <p className="text-[11px] text-muted-foreground">
                      Skill: {q.skill_name} • Difficulty: {q.difficulty}/4
                    </p>
                    {isAnswered ? (
                      <p className="text-xs text-primary font-medium">
                        Selected: Option {selectedIdx + 1} ("{q.options[selectedIdx]}")
                      </p>
                    ) : (
                      <p className="text-xs text-destructive font-medium">Not answered yet</p>
                    )}
                  </div>

                  <Badge variant={isAnswered ? "outline" : "destructive"} className="text-[10px] shrink-0">
                    {isAnswered ? "Answered" : "Unanswered"}
                  </Badge>
                </button>
              );
            })}
          </CardContent>
          <CardFooter className="flex justify-between border-t border-white/5 pt-4">
            <Button
              variant="outline"
              size="sm"
              onClick={() => setIsReviewMode(false)}
              className="text-xs"
            >
              Back to Questions
            </Button>
            <Button
              size="sm"
              onClick={() => setShowSubmitConfirmation(true)}
              disabled={submitting || !attemptId || !allAnswered}
              className="gap-1.5 text-xs shadow-glow"
            >
              Submit Assessment
              <Send className="h-3.5 w-3.5" />
            </Button>
          </CardFooter>
        </Card>
      ) : (
        /* Single Question View */
        <Card className="border-white/5 bg-navy-900/60 shadow-sm">
          <CardHeader className="space-y-3">
            <div className="flex items-center justify-between">
              <Badge variant="outline" className="text-xs gap-1">
                <Layers className="h-3 w-3 text-primary" />
                Skill: {currentQuestion.skill_name}
              </Badge>
              <Badge variant="secondary" className="text-[10px]">
                Difficulty {currentQuestion.difficulty} / 4
              </Badge>
            </div>
            <CardTitle className="text-base sm:text-lg font-medium text-foreground leading-relaxed">
              <span className="text-primary font-bold mr-2">Q{currentIndex + 1}.</span>
              {currentQuestion.prompt}
            </CardTitle>
          </CardHeader>

          <CardContent className="space-y-3">
            {currentQuestion.options.map((optionText, optIdx) => {
              const isSelected = selectedAnswers[currentQuestion.id] === optIdx;

              return (
                <button
                  key={optIdx}
                  type="button"
                  onClick={() => handleSelectOption(currentQuestion.id, optIdx)}
                  aria-pressed={isSelected}
                  className={`w-full text-left p-3.5 rounded-xl border transition-all text-xs sm:text-sm flex items-start gap-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                    isSelected
                      ? "border-primary bg-primary/15 text-foreground shadow-glow-sm"
                      : "border-white/5 bg-secondary/30 text-muted-foreground hover:bg-secondary/60 hover:text-foreground"
                  }`}
                >
                  <span
                    className={`h-5 w-5 rounded-full border flex items-center justify-center text-[10px] font-mono shrink-0 mt-0.5 ${
                      isSelected
                        ? "border-primary bg-primary text-primary-foreground font-bold"
                        : "border-white/20 text-muted-foreground"
                    }`}
                  >
                    {String.fromCharCode(65 + optIdx)}
                  </span>
                  <span className="leading-relaxed">{optionText}</span>
                </button>
              );
            })}
          </CardContent>

          <CardFooter className="flex items-center justify-between border-t border-white/5 pt-4">
            <Button
              variant="outline"
              size="sm"
              disabled={currentIndex === 0}
              onClick={() => setCurrentIndex((prev) => Math.max(0, prev - 1))}
              className="gap-1 text-xs"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Previous
            </Button>

            {currentIndex < totalQuestions - 1 ? (
              <Button
                size="sm"
                onClick={() => setCurrentIndex((prev) => Math.min(totalQuestions - 1, prev + 1))}
                className="gap-1 text-xs"
              >
                Next
                <ArrowRight className="h-3.5 w-3.5" />
              </Button>
            ) : (
              <Button
                size="sm"
                onClick={() => setIsReviewMode(true)}
                className="gap-1.5 text-xs shadow-glow"
              >
                Review & Submit
                <Send className="h-3.5 w-3.5" />
              </Button>
            )}
          </CardFooter>
        </Card>
      )}
      <ConfirmationDialog
        open={showSubmitConfirmation}
        title="Submit this assessment?"
        description={`You have answered all ${totalQuestions} questions. Once submitted, your answers will be graded and added to your skill evidence.`}
        confirmLabel="Confirm submission"
        pending={submitting}
        onCancel={() => setShowSubmitConfirmation(false)}
        onConfirm={() => void handleSubmit()}
      />
    </div>
  );
}
