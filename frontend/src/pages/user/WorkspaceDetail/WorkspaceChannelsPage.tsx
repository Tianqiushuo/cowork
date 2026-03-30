import { useParams } from 'react-router-dom';
import ChannelsPage from './ChannelsPage';

export default function WorkspaceChannelsPage() {
  const { id } = useParams<{ id: string }>();

  if (!id) return null;

  return <ChannelsPage workspaceId={id} />;
}
