/** Keeps a fault in one area from taking the whole page down. React only offers this as a class. */
import { Component, type ReactNode } from 'react'
import { Button } from './Button'

export class Guard extends Component<{ area: string; children: ReactNode }, { broken: boolean }> {
  state = { broken: false }

  static getDerivedStateFromError() {
    return { broken: true }
  }

  render() {
    if (!this.state.broken) return this.props.children
    return (
      <div className="guard" role="alert">
        <p>{this.props.area} ran into a fault. The rest of the page still works.</p>
        <Button look="solid" onClick={() => this.setState({ broken: false })}>Try again</Button>
      </div>
    )
  }
}
