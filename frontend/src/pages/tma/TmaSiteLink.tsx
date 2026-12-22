import { Link, type LinkProps } from 'react-router-dom';

export default function TmaSiteLink(props: LinkProps) {
  const framed = window.self !== window.top;
  return <Link {...props} target={framed ? '_blank' : undefined} rel={framed ? 'noopener noreferrer' : undefined} />;
}
