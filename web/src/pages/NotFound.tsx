import { Link } from 'react-router-dom';
import { EmptyState, Button } from '@/components/ui';

export default function NotFound() {
  return <EmptyState title="This page does not exist." action={<Link to="/"><Button variant="primary">Go home</Button></Link>} />;
}
