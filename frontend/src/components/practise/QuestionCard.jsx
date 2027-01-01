import FocusedHeading from "./FocusedHeading";

export default function QuestionCard({ question }) {
  const { chapter_number: number, chapter_title: title } = question;
  return (
    <header>
      <p className="practise-chapter">
        {number ? `Chapter ${number}: ${title}` : title}
        {question.is_review && <span className="review-tag">Review</span>}
      </p>
      <FocusedHeading className="practise-question">{question.question}</FocusedHeading>
    </header>
  );
}
